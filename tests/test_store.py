"""Tests fuer die Speicher-Grundlage (GO-28). Nur synthetische Daten, alles unter tmp_path."""
import ast
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from goae import config

REPO = Path(__file__).resolve().parents[1]


def test_ac_ops_02_database_url_from_env(monkeypatch, tmp_path):
    url = "sqlite:///" + (tmp_path / "other.db").as_posix()
    monkeypatch.setenv("GOAE_DATABASE_URL", url)
    assert config.database_url() == url


def test_ac_ops_02_default_url_is_sqlite_file_in_storage_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("GOAE_DATABASE_URL", raising=False)
    monkeypatch.setenv("GOAE_STORAGE_DIR", str(tmp_path / "st"))
    expected = "sqlite:///" + (config.storage_dir() / "goae_store.db").as_posix()
    assert config.database_url() == expected


def test_ac_ops_02_postgres_url_passed_through_unchanged(monkeypatch):
    url = "postgresql://" + "u:" + "pw" + "@localhost:5432/goae"
    monkeypatch.setenv("GOAE_DATABASE_URL", url)
    assert config.database_url() == url
    assert make_url(config.database_url()).get_backend_name() == "postgresql"


def test_ac_ops_02_sqlalchemy_pinned_in_requirements():
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "SQLAlchemy==2.1.10" in lines
    assert not any("pytestSQLAlchemy" in l or l.startswith("pytest") and "SQLAlchemy" in l for l in lines)
    assert lines.index("SQLAlchemy==2.1.10") < lines.index("pytest")
    assert (REPO / "requirements.txt").read_text(encoding="utf-8").endswith("\n")


def test_ac_ops_03_storage_dir_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("GOAE_STORAGE_DIR", str(tmp_path / "a" / ".." / "st"))
    assert config.storage_dir() == (tmp_path / "st").resolve()
    assert config.documents_dir() == (tmp_path / "st").resolve() / "documents"
    assert not (tmp_path / "st").exists()


def test_ac_ops_03_default_storage_dir_is_root_var(monkeypatch, tmp_path):
    monkeypatch.delenv("GOAE_STORAGE_DIR", raising=False)
    monkeypatch.setattr(config, "ROOT", tmp_path)
    assert config.storage_dir() == (tmp_path / "var").resolve()


def test_ac_ops_03_var_is_gitignored():
    lines = [l.strip() for l in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()]
    assert "var/" in lines


# ---------------------------------------------------------------- Task 2: Grundgeruest store.py

STORE_PY = REPO / "src" / "goae" / "core" / "store.py"


def _store_tree():
    return ast.parse(STORE_PY.read_text(encoding="utf-8"))


def _code_string_constants(tree):
    """Alle String-Literale im Code, ohne Docstrings (Kommentare sind nie im AST)."""
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                docstrings.add(id(body[0].value))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings]


def _is_config_database_url_call(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "database_url" and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "config" and not node.args and not node.keywords)


def test_ac_ops_02_store_uses_configured_url(monkeypatch, tmp_path):
    from goae.core import store

    target = tmp_path / "elsewhere" / "custom.db"
    target.parent.mkdir()
    monkeypatch.setenv("GOAE_DATABASE_URL", "sqlite:///" + target.as_posix())
    store.reset()
    store._engine()
    assert target.is_file()
    assert not (config.storage_dir() / "goae_store.db").exists()


def test_ac_ops_02_store_code_has_no_hardwired_db_or_sqlite_sql():
    tree = _store_tree()
    assert not [s for s in _code_string_constants(tree) if "sqlite" in s.lower()]
    called = {n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", None)
              for n in ast.walk(tree) if isinstance(n, ast.Call)}
    assert not {"text", "exec_driver_sql"} & called
    engine_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                    and (getattr(n.func, "id", None) == "create_engine"
                         or getattr(n.func, "attr", None) == "create_engine")]
    assert engine_calls
    assigned_from_config = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                            and _is_config_database_url_call(n.value)
                            for t in n.targets if isinstance(t, ast.Name)}
    for call in engine_calls:
        arg = call.args[0]
        assert _is_config_database_url_call(arg) or (isinstance(arg, ast.Name) and arg.id in assigned_from_config)


def test_ac_ops_02_database_url_password_not_in_errors_or_logs(monkeypatch, caplog):
    from goae.core import store

    pw = "Pw" + "Marker" + "9137"
    monkeypatch.setenv("GOAE_DATABASE_URL", "postgresql+goaefakedriver://u:" + pw + "@localhost/db")
    store.reset()
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(store.StoreConfigError) as info:
            store._engine()
    exc = info.value
    assert isinstance(exc, store.StoreError)
    assert pw not in str(exc) and pw not in repr(exc) and pw not in caplog.text
    assert exc.__cause__ is None and exc.__context__ is None


def test_ac_ops_02_unreachable_postgres_without_driver_hides_password(monkeypatch, caplog):
    from goae.core import store

    pw = "Pw" + "Marker" + "5521"
    monkeypatch.setenv("GOAE_DATABASE_URL", "postgresql://u:" + pw + "@localhost:1/db")
    store.reset()
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(store.StoreConfigError) as info:
            store._engine()
    exc = info.value
    assert pw not in str(exc) and pw not in repr(exc) and pw not in caplog.text
    assert exc.__cause__ is None and exc.__context__ is None


def test_ac_ops_02_unwritable_storage_dir_is_config_error_without_path(monkeypatch, tmp_path):
    from goae.core import store

    blocker = tmp_path / ("Blocker" + "Marker")
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("GOAE_STORAGE_DIR", str(blocker / "sub"))
    store.reset()
    with pytest.raises(store.StoreConfigError) as info:
        store._engine()
    exc = info.value
    assert "BlockerMarker" not in str(exc) and "BlockerMarker" not in repr(exc)
    assert exc.__cause__ is None and exc.__context__ is None


def test_ac_ops_03_store_takes_paths_only_from_config():
    tree = _store_tree()
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "__file__" not in names
    assert not {"environ", "getenv"} & (attrs | names)
    assert not {"/data", "var"} & set(_code_string_constants(tree))


def test_ac_ops_03_import_creates_no_files(tmp_path):
    storage = tmp_path / "not_yet"
    root_var = REPO / "var"
    existed_before = root_var.exists()
    script = (
        "import dotenv; dotenv.load_dotenv = lambda *a, **k: False\n"
        "import goae.config, goae.core.store, goae.service\n"
    )
    env = {k: v for k, v in os.environ.items() if k != "GOAE_DATABASE_URL"}
    env["PYTHONPATH"] = str(REPO / "src")
    env["GOAE_STORAGE_DIR"] = str(storage)
    proc = subprocess.run([sys.executable, "-c", script], env=env, cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-500:]
    assert not storage.exists()
    assert root_var.exists() == existed_before


def test_ac_sec_05_engine_created_with_hide_parameters():
    from goae.core import store

    engine = store._engine()
    assert engine.hide_parameters is True
    assert not engine.echo


def test_ac_sec_05_new_id_is_hex_and_check_id_rejects_everything_else():
    from goae.core import store

    good = store._new_id()
    assert store._new_id() != good
    store._check_id(good)
    bad = ["", "../x", "A" * 32, "a" * 31, "a" * 33, "g" * 32, good + "\n", "a" * 31 + "/"]
    for value in bad:
        with pytest.raises(store.DocumentNotFound) as info:
            store._check_id(value)
        assert value not in str(info.value) or value == ""
        with pytest.raises(store.AnalysisNotFound):
            store._check_id(value, store.AnalysisNotFound)
