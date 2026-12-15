"""Tests fuer die Speicher-Grundlage (GO-28). Nur synthetische Daten, alles unter tmp_path."""
from pathlib import Path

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
