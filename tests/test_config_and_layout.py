"""Absicherung der Projektstruktur: Pfade, Daten und Imports (Regressionsschutz fuer das Refactoring)."""
import ast
import importlib
import json
import re
import sqlite3
from pathlib import Path

import pytest

from goae import config

SRC = Path(config.PACKAGE_DIR)
PY_FILES = sorted(SRC.rglob("*.py")) + sorted((config.ROOT / "scripts").glob("*.py"))


# --- Pfade -----------------------------------------------------------------------------------

def test_root_is_the_project_directory():
    assert (config.ROOT / "pyproject.toml").is_file()
    assert (config.ROOT / "src" / "goae").is_dir()


@pytest.mark.parametrize("name", ["DATA_DIR", "DB_PATH", "GENERAL_PROVISIONS_PATH", "MAPPINGS_PATH",
                                  "GOLDEN_TEST_PATH", "ASSETS_DIR"])
def test_configured_paths_exist(name):
    assert getattr(config, name).exists(), f"{name} -> {getattr(config, name)}"


def test_logo_asset_exists():
    assert (config.ASSETS_DIR / "capgemini_invent_logo.svg").is_file()


def test_data_files_live_in_the_package_and_logs_at_project_root():
    for path in (config.DB_PATH, config.GENERAL_PROVISIONS_PATH, config.MAPPINGS_PATH, config.GOLDEN_TEST_PATH):
        assert path.parent == config.DATA_DIR
    assert config.LOG_DIR == config.ROOT / "logs"       # README und .gitignore erwarten logs/ im Projektordner


def test_load_env_reads_nearest_env_file(tmp_path, monkeypatch):
    project = tmp_path / "proj"
    (project / "pkg").mkdir(parents=True)
    (project / ".env").write_text("ANTHROPIC_API_KEY=aus-der-env-datei\n", encoding="utf-8")
    monkeypatch.setattr(config, "PACKAGE_DIR", project / "pkg")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "alter-wert")       # Fixture raeumt den Wert nach dem Test auf

    assert config.load_env() == project / ".env"
    import os
    assert os.environ["ANTHROPIC_API_KEY"] == "aus-der-env-datei"


# --- Daten -----------------------------------------------------------------------------------

def test_shipped_database_contains_both_goae_versions():
    con = sqlite3.connect(f"file:{config.DB_PATH.as_posix()}?mode=ro", uri=True)    # read-only, keine Schema-Skripte
    try:
        versions = {r[0] for r in con.execute("SELECT DISTINCT version FROM goae_chunks")}
        count = con.execute("SELECT COUNT(*) FROM goae_chunks").fetchone()[0]
    finally:
        con.close()
    assert len(versions) >= 2 and count > 0


def test_golden_test_set_has_expected_shape():
    data = json.loads(config.GOLDEN_TEST_PATH.read_text(encoding="utf-8"))
    assert data["_disclaimer"] and data["cases"]
    for case in data["cases"]:
        assert {"document", "file_path", "expected_min_updates"} <= set(case)


@pytest.mark.xfail(reason="Die Referenzdokumente des Golden-Test-Sets liegen in context/, das nicht im Repo ist. "
                          "Entweder Dateien nachliefern oder file_path anpassen.")
def test_golden_test_set_reference_documents_exist():
    data = json.loads(config.GOLDEN_TEST_PATH.read_text(encoding="utf-8"))
    missing = [c["file_path"] for c in data["cases"] if not (config.ROOT / c["file_path"]).is_file()]
    assert missing == []


# --- Imports ---------------------------------------------------------------------------------

def _goae_imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "goae":
            yield node.module, [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "goae":
                    yield alias.name, []


@pytest.mark.parametrize("path", PY_FILES, ids=lambda p: str(p.relative_to(config.ROOT)))
def test_goae_imports_resolve(path):
    """Jedes `from goae.x import y` zeigt auf ein existierendes Modul und Attribut. Gilt auch fuer app.py,
    die sich nicht importieren laesst (fuehrt Streamlit-Code beim Import aus)."""
    for module_name, names in _goae_imports(path):
        module = importlib.import_module(module_name)
        for name in names:
            assert hasattr(module, name) or _is_submodule(module_name, name), f"{module_name}.{name} fehlt"


def _is_submodule(package: str, name: str) -> bool:
    try:
        importlib.import_module(f"{package}.{name}")
        return True
    except ImportError:
        return False


LEGACY = re.compile(r"^\s*(?:from|import)\s+(?:src\.|goae_|avb_|llm_|env_config|diff_viewer|doc_convert)", re.M)


@pytest.mark.parametrize("path", PY_FILES, ids=lambda p: str(p.relative_to(config.ROOT)))
def test_no_legacy_flat_imports(path):
    assert not LEGACY.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", [p for p in PY_FILES if p.name not in ("config.py", "app.py")
                                  and p.parent.name != "scripts"],
                         ids=lambda p: str(p.relative_to(config.ROOT)))
def test_paths_are_centralised_in_config(path):
    """Datei-/Ordnerpfade kommen aus goae.config, nicht aus `Path(__file__)` in Fachmodulen."""
    assert "Path(__file__)" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("module", [
    "goae.config", "goae.core.db", "goae.core.parser", "goae.core.doc_convert", "goae.core.llm_logger",
    "goae.avb.avb_updater", "goae.avb.avb_requirements", "goae.avb.avb_coverage_check", "goae.ui.diff_viewer",
    "goae.core.store",
])
def test_core_modules_import_without_streamlit(module):
    importlib.import_module(module)


def test_ui_log_view_imports_when_streamlit_is_available():
    pytest.importorskip("streamlit")
    importlib.import_module("goae.ui.llm_log_view")
