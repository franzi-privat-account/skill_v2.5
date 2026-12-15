"""Speicher-Grundlage (GO-28): Datenbankzugriff nur über SQLAlchemy.

Datenbank-URL und Ordner kommen aus `goae.config`. Beim Import wird nichts angelegt; Ordner und Schema
entstehen beim ersten Zugriff. Fehler verlassen das Modul nur als `StoreError` mit Metadaten (ID,
Prüfsumme, Status), ohne Cause und Context, damit keine Dokumentinhalte, Namen oder Zugangsdaten
durchsickern.
"""
import hashlib
import os
import re
import tempfile
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from goae import config


class StoreError(Exception):
    """Basis aller Fehler des Speichers."""


class DocumentNotFound(StoreError):
    pass


class AnalysisNotFound(StoreError):
    pass


class DocumentCorrupt(StoreError):
    pass


class StoreConfigError(StoreError):
    pass


class StoreWriteError(StoreError):
    pass


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    original_name: Mapped[str] = mapped_column(String)
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class AnalysisResult(Base):
    __tablename__ = "analysis_results"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"))
    version_old: Mapped[str] = mapped_column(String)
    version_new: Mapped[str] = mapped_column(String)
    model: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    payload: Mapped[dict] = mapped_column(JSON)


_ID_RE = re.compile(r"[0-9a-f]{32}")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_ENGINES: dict[str, Engine] = {}


def _now() -> datetime:
    """Naive UTC-Zeit; einheitlich für alle Datenbanken."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id() -> str:
    return uuid.uuid4().hex


def _check_id(value, error=DocumentNotFound) -> None:
    """Prüft das ID-Format vor jedem Datenbank- und Dateizugriff. Der Wert kommt nie in den Fehlertext."""
    if not (isinstance(value, str) and _ID_RE.fullmatch(value)):
        what = "Analyse" if error is AnalysisNotFound else "Dokument"
        raise error(f"{what} nicht gefunden (ungültige ID)")


def _engine() -> Engine:
    """Engine für die aktuell konfigurierte URL (pro URL gecacht); legt Ordner und Schema beim ersten Zugriff an."""
    url = config.database_url()
    cached = _ENGINES.get(url)
    if cached is not None:
        return cached
    engine = None
    failed = False
    try:
        config.storage_dir().mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, hide_parameters=True)
        Base.metadata.create_all(engine)
    except Exception:
        failed = True
    if failed:
        if engine is not None:
            engine.dispose()
        raise StoreConfigError("Speicher nicht verfügbar (Konfiguration)") from None
    _ENGINES[url] = engine
    return engine


def reset() -> None:
    """Gibt alle Engines frei (simuliert einen Neustart; räumt in Tests auf)."""
    engines = list(_ENGINES.values())
    _ENGINES.clear()
    for engine in engines:
        engine.dispose()


def _sha256(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def _write_document_file(sha: str, raw_bytes: bytes) -> None:
    """Legt die Bytes unter `<documents>/<sha[:2]>/<sha>` ab. Eine vorhandene Datei mit richtiger Prüfsumme
    bleibt unberührt, eine abweichende wird atomar ersetzt (Temp-Datei und `os.replace`)."""
    folder = config.documents_dir() / sha[:2]
    target = folder / sha
    if target.is_file() and _sha256(target.read_bytes()) == sha:
        return
    folder.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw_bytes)
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def put_document(name: str, raw_bytes: bytes) -> str:
    """Speichert ein Dokument einmal je Prüfsumme und legt einen Datenbankeintrag (ID) an.

    Der Eintrag enthält Prüfsumme, Originalname und Größe, nicht den Inhalt. Der Name geht nie in einen Pfad.
    Dasselbe Dokument zweimal ergibt eine Datei, aber zwei IDs mit derselben Prüfsumme."""
    sha = _sha256(raw_bytes)
    engine = _engine()
    document_id = _new_id()
    failed = False
    try:
        _write_document_file(sha, raw_bytes)
        with Session(engine) as session, session.begin():
            session.add(Document(id=document_id, sha256=sha, original_name=name,
                                 size=len(raw_bytes), created_at=_now()))
    except (SQLAlchemyError, OSError):
        failed = True
    if failed:
        raise StoreWriteError(f"Dokument konnte nicht gespeichert werden (Prüfsumme {sha})") from None
    return document_id


def get_document(document_id: str) -> dict:
    """Lädt ein Dokument nur über seine ID: `{"id", "name", "sha256", "size", "raw_bytes"}`.

    Der Dateipfad entsteht ausschließlich aus der gespeicherten Prüfsumme, deren Format vor jedem
    Dateizugriff geprüft wird. Nach dem Lesen wird die Prüfsumme kontrolliert."""
    _check_id(document_id)
    engine = _engine()
    failed = False
    row = None
    try:
        with Session(engine) as session:
            doc = session.get(Document, document_id)
            if doc is not None:
                row = (doc.sha256, doc.original_name, doc.size)
    except SQLAlchemyError:
        failed = True
    if failed:
        raise StoreError(f"Dokument konnte nicht geladen werden (ID {document_id})") from None
    if row is None:
        raise DocumentNotFound(f"Dokument nicht gefunden (ID {document_id})")
    sha, name, size = row
    if not _SHA_RE.fullmatch(sha or ""):
        raise DocumentCorrupt(f"Dokument beschädigt (ID {document_id}, ungültige Prüfsumme)")
    raw_bytes = None
    try:
        raw_bytes = (config.documents_dir() / sha[:2] / sha).read_bytes()
    except OSError:
        failed = True
    if failed:
        raise DocumentCorrupt(f"Dokumentdatei fehlt (ID {document_id}, Prüfsumme {sha})") from None
    if _sha256(raw_bytes) != sha:
        raise DocumentCorrupt(f"Dokumentdatei beschädigt (ID {document_id}, Prüfsumme {sha})")
    return {"id": document_id, "name": name, "sha256": sha, "size": size, "raw_bytes": raw_bytes}


def put_analysis(document_id: str, payload: dict, *, version_old: str, version_new: str, model: str) -> str:
    """Speichert ein Analyseergebnis (JSON-Payload) zu einem vorhandenen Dokument und liefert die Analyse-ID.

    Versionen und Modell stehen nur in ihren Spalten. Dass das Dokument existiert, prüft die Funktion
    selbst, weil der Fremdschlüssel nicht von jeder Datenbank erzwungen wird."""
    _check_id(document_id)
    engine = _engine()
    analysis_id = _new_id()
    failed = False
    missing = False
    try:
        with Session(engine) as session, session.begin():
            if session.get(Document, document_id) is None:
                missing = True
            else:
                session.add(AnalysisResult(id=analysis_id, document_id=document_id, version_old=version_old,
                                           version_new=version_new, model=model, created_at=_now(),
                                           payload=payload))
    except SQLAlchemyError:
        failed = True
    if failed:
        raise StoreWriteError(f"Analyse konnte nicht gespeichert werden (Dokument-ID {document_id})") from None
    if missing:
        raise DocumentNotFound(f"Dokument nicht gefunden (ID {document_id})")
    return analysis_id


def get_analysis(analysis_id: str) -> dict:
    """Lädt ein Analyseergebnis über seine ID: `payload`, `document_id`, `version_old`, `version_new`,
    `model`, `created_at` (naive UTC-Zeit)."""
    _check_id(analysis_id, AnalysisNotFound)
    engine = _engine()
    failed = False
    result = None
    try:
        with Session(engine) as session:
            row = session.get(AnalysisResult, analysis_id)
            if row is not None:
                result = {"payload": row.payload, "document_id": row.document_id,
                          "version_old": row.version_old, "version_new": row.version_new,
                          "model": row.model, "created_at": row.created_at}
    except SQLAlchemyError:
        failed = True
    if failed:
        raise StoreError(f"Analyse konnte nicht geladen werden (ID {analysis_id})") from None
    if result is None:
        raise AnalysisNotFound(f"Analyse nicht gefunden (ID {analysis_id})")
    return result
