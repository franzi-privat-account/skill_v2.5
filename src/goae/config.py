"""Zentrale Pfade und Umgebungs-Konfiguration für den GoÄ Intelligence Layer.

Alle Module importieren ihre Pfade von hier, damit Dateien verschoben werden können,
ohne dass verstreute `Path(__file__).parent / ...`-Konstanten brechen.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

PACKAGE_DIR = Path(__file__).resolve().parent          # src/goae
ROOT = PACKAGE_DIR.parents[1]                          # Projektwurzel
DATA_DIR = PACKAGE_DIR / "data"
ASSETS_DIR = ROOT / "assets"
LOG_DIR = ROOT / "logs"

DB_PATH = DATA_DIR / "goae_versions.db"
GENERAL_PROVISIONS_PATH = DATA_DIR / "goae_general_provisions_delta.json"
MAPPINGS_PATH = DATA_DIR / "mappings.json"
GOLDEN_TEST_PATH = DATA_DIR / "golden_test_set.json"


def storage_dir() -> Path:
    """Speicherordner (Datenbank und Dokumente): `GOAE_STORAGE_DIR`, sonst `ROOT/var`.

    Liest die Umgebung bei jedem Aufruf und legt nichts an (GO-28)."""
    value = os.environ.get("GOAE_STORAGE_DIR")
    return (Path(value) if value else ROOT / "var").resolve()


def documents_dir() -> Path:
    """Ordner der Dokumentdateien unterhalb des Speicherordners."""
    return storage_dir() / "documents"


def database_url() -> str:
    """Datenbank-URL: `GOAE_DATABASE_URL`, sonst eine SQLite-Datei im Speicherordner."""
    value = os.environ.get("GOAE_DATABASE_URL")
    if value:
        return value
    return "sqlite:///" + (storage_dir() / "goae_store.db").as_posix()


def load_env() -> Path | None:
    """Lädt die nächstgelegene .env: erst im Projektordner, dann in den übergeordneten Ordnern
    (z.B. eine gemeinsame .env im übergeordneten Projektordner für mehrere Versionen)."""
    for folder in [PACKAGE_DIR, *PACKAGE_DIR.parents]:
        env_file = folder / ".env"
        if env_file.is_file():
            load_dotenv(env_file, override=True)
            return env_file
    return None


ENV_FILE = load_env()
