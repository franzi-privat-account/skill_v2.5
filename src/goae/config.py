"""Zentrale Pfade und Umgebungs-Konfiguration für den GoÄ Intelligence Layer.

Alle Module importieren ihre Pfade von hier, damit Dateien verschoben werden können,
ohne dass verstreute `Path(__file__).parent / ...`-Konstanten brechen.
"""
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
