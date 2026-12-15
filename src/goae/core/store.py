"""Speicher-Grundlage (GO-28): Datenbankzugriff nur über SQLAlchemy.

Datenbank-URL und Ordner kommen aus `goae.config`. Beim Import wird nichts angelegt; Ordner und Schema
entstehen beim ersten Zugriff. Fehler verlassen das Modul nur als `StoreError` mit Metadaten (ID,
Prüfsumme, Status), ohne Cause und Context, damit keine Dokumentinhalte, Namen oder Zugangsdaten
durchsickern.
"""
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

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
