"""Gemeinsame Fixtures. Kein Test spricht die produktive Datenbank, das echte logs/-Verzeichnis
oder die Anthropic-API an."""
import pytest

from goae.core import db


@pytest.fixture
def make_db(tmp_path, monkeypatch):
    """Leere, isolierte SQLite-DB mit dem produktiven Schema.

    Liefert `seed(version, rows)`; rows = [(code, raw_text, fee_value, chapter), ...].
    Chunk-Tabelle und FTS-Index werden wie in der echten DB synchron befuellt.
    """
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test_goae.db")

    def seed(version, rows):
        conn = db.get_connection()
        for code, text, fee, chapter in rows:
            conn.execute(
                "INSERT INTO goae_chunks(version, code, chapter, raw_text, fee_value, fee_currency) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (version, code, chapter, text, fee, "EUR" if fee is not None else None),
            )
            conn.execute(
                "INSERT INTO goae_fts(version, code, raw_text) VALUES (?, ?, ?)",
                (version, code, text),
            )
        conn.commit()
        conn.close()

    return seed


@pytest.fixture
def isolated_llm_log(tmp_path, monkeypatch):
    """Leitet das KI-Protokoll in ein temporaeres Verzeichnis um und stellt das Modell zurueck."""
    from goae.core import llm_logger

    monkeypatch.setattr(llm_logger, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(llm_logger, "LOG_FILE", tmp_path / "logs" / "llm_calls.jsonl")
    previous = llm_logger.current_model()
    yield llm_logger
    llm_logger.set_model(previous)


@pytest.fixture
def fresh_provisions_cache(monkeypatch):
    """avb_updater cached die Paragraphen-Referenzdateien prozessweit pro Pfad; Tests starten mit leerem Cache."""
    from goae.avb import avb_updater

    monkeypatch.setattr(avb_updater, "_GENERAL_PROVISIONS_CACHE", {})
    return avb_updater


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    """Leitet den Speicher (GO-28) jedes Tests nach tmp_path um. Kein Test darf in `ROOT/var` oder in eine
    per `.env` konfigurierte echte Datenbank schreiben. Nach dem Test werden alle Engines freigegeben."""
    from goae.core import store

    monkeypatch.setenv("GOAE_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.delenv("GOAE_DATABASE_URL", raising=False)
    yield
    store.reset()
