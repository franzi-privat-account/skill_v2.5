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


# ---------------------------------------------------------------- Task 3: Dokumentenspeicher

import hashlib  # noqa: E402

CONTENT_MARKER = "Geheim" + "Marker" + "4711"
NAME_MARKER = "Name" + "Marker" + "2468"


def _payload(text=CONTENT_MARKER):
    return ("Synthetischer Inhalt " + text).encode("utf-8")


def _files_under(folder):
    return sorted(p for p in Path(folder).rglob("*") if p.is_file())


def _doc_rows():
    from goae.core import store

    with store.Session(store._engine()) as s:
        return [(d.id, d.sha256, d.original_name, d.size) for d in s.query(store.Document).all()]


def test_ac_ops_03_documents_and_db_live_under_storage_dir(tmp_path):
    from goae.core import store

    doc_id = store.put_document("a.docx", _payload())
    store.reset()
    storage = config.storage_dir()
    assert storage == (tmp_path / "storage").resolve()
    assert (storage / "goae_store.db").is_file()
    sha = hashlib.sha256(_payload()).hexdigest()
    assert (config.documents_dir() / sha[:2] / sha).is_file()
    assert all(storage in p.parents for p in _files_under(tmp_path))
    assert store.get_document(doc_id)["sha256"] == sha


def test_ac_pers_01_document_file_named_by_sha256():
    from goae.core import store

    raw = _payload()
    store.put_document("a.docx", raw)
    sha = hashlib.sha256(raw).hexdigest()
    files = _files_under(config.documents_dir())
    assert files == [config.documents_dir() / sha[:2] / sha]
    assert files[0].read_bytes() == raw


def test_ac_pers_01_same_document_twice_one_file_two_ids_same_checksum():
    from goae.core import store

    raw = _payload()
    first = store.put_document("eins.docx", raw)
    second = store.put_document("zwei.docx", raw)
    assert first != second
    assert len(_files_under(config.documents_dir())) == 1
    a, b = store.get_document(first), store.get_document(second)
    assert a["sha256"] == b["sha256"] == hashlib.sha256(raw).hexdigest()
    assert (a["name"], b["name"]) == ("eins.docx", "zwei.docx")
    assert a["raw_bytes"] == b["raw_bytes"] == raw


def test_ac_pers_01_db_row_has_checksum_name_size_not_content():
    from goae.core import store

    raw = _payload()
    doc_id = store.put_document(NAME_MARKER + ".docx", raw)
    assert set(store.Document.__table__.columns.keys()) == {"id", "sha256", "original_name", "size", "created_at"}
    assert _doc_rows() == [(doc_id, hashlib.sha256(raw).hexdigest(), NAME_MARKER + ".docx", len(raw))]
    store.reset()
    assert CONTENT_MARKER.encode() not in (config.storage_dir() / "goae_store.db").read_bytes()


def test_ac_pers_01_corrupted_existing_file_is_repaired_on_store():
    from goae.core import store

    raw = _payload()
    store.put_document("a.docx", raw)
    sha = hashlib.sha256(raw).hexdigest()
    target = config.documents_dir() / sha[:2] / sha
    target.write_bytes(b"kaputt")
    doc_id = store.put_document("a.docx", raw)
    assert target.read_bytes() == raw
    assert _files_under(config.documents_dir()) == [target]
    assert store.get_document(doc_id)["raw_bytes"] == raw


def test_ac_pers_01_load_detects_corrupted_file_without_content_in_error():
    from goae.core import store

    raw = _payload()
    doc_id = store.put_document(NAME_MARKER + ".docx", raw)
    sha = hashlib.sha256(raw).hexdigest()
    (config.documents_dir() / sha[:2] / sha).write_bytes(_payload("Anders" + CONTENT_MARKER))
    with pytest.raises(store.DocumentCorrupt) as info:
        store.get_document(doc_id)
    text = str(info.value) + repr(info.value)
    assert doc_id in text and sha in text
    assert CONTENT_MARKER not in text and NAME_MARKER not in text
    assert info.value.__cause__ is None and info.value.__context__ is None


@pytest.mark.parametrize("name", ["../x.docx", "..\\x.docx", "/tmp/x.docx", "C:\\x.docx"])
def test_ac_sec_05_traversal_name_stays_inside_storage_dir(tmp_path, name):
    from goae.core import store

    doc_id = store.put_document(name, _payload())
    store.reset()
    storage = config.storage_dir()
    assert {p.name for p in tmp_path.iterdir()} == {"storage"}
    assert all(storage in p.parents for p in _files_under(tmp_path))
    assert all(len(p.name) == 64 or p.name.startswith("goae_store.db") for p in _files_under(tmp_path))
    assert store.get_document(doc_id)["name"] == name


def test_ac_sec_05_document_loaded_only_by_id():
    from goae.core import store

    raw = _payload()
    store.put_document("vertrag.docx", raw)
    for value in ["vertrag.docx", "../vertrag.docx", hashlib.sha256(raw).hexdigest(), "a" * 32]:
        with pytest.raises(store.DocumentNotFound) as info:
            store.get_document(value)
        assert "vertrag" not in str(info.value)
        if value != "a" * 32:
            assert value not in str(info.value)


def test_ac_sec_05_invalid_id_rejected_before_any_access(monkeypatch):
    from goae.core import store

    def forbidden(*a, **k):
        raise AssertionError("Zugriff vor ID-Prüfung")

    monkeypatch.setattr(store, "_engine", forbidden)
    monkeypatch.setattr(store, "Session", forbidden)
    for attr in ("open", "read_bytes", "is_file", "exists"):
        monkeypatch.setattr(Path, attr, forbidden)
    good = "a" * 32
    for value in ["../x", "A" * 32, "a" * 31, "a" * 33, "", good + "\n", "..\\" + "a" * 29, None]:
        with pytest.raises(store.DocumentNotFound) as info:
            store.get_document(value)
        assert value is None or value == "" or value not in str(info.value)


def test_ac_sec_05_manipulated_checksum_entry_rejected_without_path_access(monkeypatch, tmp_path):
    from goae.core import store

    doc_id = store.put_document("a.docx", _payload())
    bait = tmp_path / "x"
    bait.write_bytes(_payload("Koeder" + CONTENT_MARKER))
    for evil in ["../../x", "../../../x", "A" * 64, "a" * 63, ""]:
        with store.Session(store._engine()) as s, s.begin():
            s.get(store.Document, doc_id).sha256 = evil
        calls = []
        real_open, real_read = Path.open, Path.read_bytes
        monkeypatch.setattr(Path, "open", lambda self, *a, **k: calls.append(self) or real_open(self, *a, **k))
        monkeypatch.setattr(Path, "read_bytes", lambda self: calls.append(self) or real_read(self))
        with pytest.raises(store.DocumentCorrupt) as info:
            store.get_document(doc_id)
        monkeypatch.setattr(Path, "open", real_open)
        monkeypatch.setattr(Path, "read_bytes", real_read)
        assert calls == []
        text = str(info.value) + repr(info.value)
        assert CONTENT_MARKER not in text and (evil not in text or evil == "")


def test_ac_sec_05_errors_name_only_id_or_checksum():
    from goae.core import store

    raw = _payload()
    doc_id = store.put_document(NAME_MARKER + ".docx", raw)
    sha = hashlib.sha256(raw).hexdigest()
    (config.documents_dir() / sha[:2] / sha).unlink()
    errors = []
    for call in (lambda: store.get_document(doc_id), lambda: store.get_document("b" * 32),
                 lambda: store.get_document(NAME_MARKER + ".docx")):
        with pytest.raises(store.StoreError) as info:
            call()
        errors.append(info.value)
    for exc in errors:
        text = str(exc) + repr(exc) + repr(vars(exc))
        assert CONTENT_MARKER not in text and NAME_MARKER not in text
        assert exc.__cause__ is None and exc.__context__ is None
    assert isinstance(errors[0], store.DocumentCorrupt) and doc_id in str(errors[0])
    assert isinstance(errors[1], store.DocumentNotFound) and isinstance(errors[2], store.DocumentNotFound)


# ---------------------------------------------------------------- Task 4: Analyseergebnisse

from datetime import datetime, timedelta, timezone  # noqa: E402


def _analysis_payload():
    return {"updates": [{"zitat": CONTENT_MARKER, "valid": True}], "usage": {"tokens": 12},
            "ratio": 0.5, "leer": None, "liste": [1, "zwei", {"drei": 3}]}


def test_ac_pers_02_store_analysis_roundtrip_after_new_connection():
    from goae.core import store

    doc_id = store.put_document("a.docx", _payload())
    payload = _analysis_payload()
    before = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    analysis_id = store.put_analysis(doc_id, payload, version_old="2023", version_new="2026",
                                     model="fake-model")
    after = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1)
    store.reset()
    loaded = store.get_analysis(analysis_id)
    assert loaded["payload"] == payload
    assert loaded["document_id"] == doc_id
    assert (loaded["version_old"], loaded["version_new"], loaded["model"]) == ("2023", "2026", "fake-model")
    assert loaded["created_at"].tzinfo is None and before <= loaded["created_at"] <= after


def test_ac_pers_02_get_analysis_unknown_or_invalid_id_names_no_value():
    from goae.core import store

    with pytest.raises(store.AnalysisNotFound) as unknown:
        store.get_analysis("c" * 32)
    with pytest.raises(store.AnalysisNotFound) as invalid:
        store.get_analysis(NAME_MARKER + "../x")
    assert "c" * 32 in str(unknown.value)
    assert NAME_MARKER not in str(invalid.value) + repr(invalid.value)


def test_ac_pers_02_save_analysis_for_unknown_document_fails_with_id_only():
    from goae.core import store

    missing = "d" * 32
    with pytest.raises(store.DocumentNotFound) as unknown:
        store.put_analysis(missing, _analysis_payload(), version_old="a", version_new="b", model="m")
    with pytest.raises(store.DocumentNotFound) as invalid:
        store.put_analysis(NAME_MARKER + "../x", _analysis_payload(), version_old="a", version_new="b",
                           model="m")
    assert missing in str(unknown.value)
    for exc in (unknown.value, invalid.value):
        text = str(exc) + repr(exc) + repr(vars(exc))
        assert CONTENT_MARKER not in text and NAME_MARKER not in text
        assert exc.__cause__ is None and exc.__context__ is None
    with store.Session(store._engine()) as s:
        assert s.query(store.AnalysisResult).count() == 0


def test_ac_sec_05_db_errors_hide_parameters(monkeypatch, caplog):
    from goae.core import store

    caplog.set_level(logging.DEBUG)
    fixed = "e" * 32
    monkeypatch.setattr(store, "_new_id", lambda: fixed)
    store.put_document("erstes.docx", _payload())
    with pytest.raises(store.StoreWriteError) as doc_info:
        store.put_document(NAME_MARKER + ".docx", _payload())
    doc_id = fixed
    store.put_analysis(doc_id, {"k": "v"}, version_old="a", version_new="b", model="m")
    with pytest.raises(store.StoreWriteError) as analysis_info:
        store.put_analysis(doc_id, {"k": CONTENT_MARKER}, version_old="a", version_new="b", model="m")
    for exc in (doc_info.value, analysis_info.value):
        assert isinstance(exc, store.StoreError)
        assert exc.__cause__ is None and exc.__context__ is None
        assert not hasattr(exc, "params")
        text = str(exc) + repr(exc) + repr(vars(exc))
        assert NAME_MARKER not in text and CONTENT_MARKER not in text
    assert NAME_MARKER not in caplog.text and CONTENT_MARKER not in caplog.text


# ---------------------------------------------------------------- Task 5a: Dokument über den Service

def _service_docx_bytes(text="Synthetischer Absatz fuer den Test."):
    import io

    import docx

    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_ac_pers_01_service_store_and_load_document_roundtrip():
    from goae import service

    raw = _service_docx_bytes()
    doc_id = service.store_document("vertrag.docx", raw)
    loaded = service.load_document(doc_id)
    assert loaded["document_id"] == doc_id
    assert loaded["name"] == "vertrag.docx"
    assert loaded["raw_bytes"] == raw
    assert "Synthetischer Absatz fuer den Test." in loaded["text"]
    assert set(service.read_document("vertrag.docx", raw)) <= set(loaded)
    assert "nur .docx" in service.load_document.__doc__


def test_ac_sec_05_service_load_document_only_by_id():
    from goae import service
    from goae.core import store

    service.store_document("vertrag.docx", _service_docx_bytes())
    for value in ["vertrag.docx", "../vertrag.docx", "a" * 32]:
        with pytest.raises(store.DocumentNotFound) as info:
            service.load_document(value)
        assert "vertrag" not in str(info.value)


# ---------------------------------------------------------------- Task 5b: Analyse über den Service

_A_TEXT = ("§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
           "§ 4.1 Leistungen werden nach Ziffer 1 erstattet.")


@pytest.fixture
def pipeline_env(make_db, isolated_llm_log, fresh_provisions_cache):
    """Isolierte Versionen-DB, Log in tmp, Provisions-Cache frisch (wie in test_service.py)."""
    return None


def _a_update(clause, section, original, proposed):
    return {
        "clause_reference": clause, "document_section": section, "original_excerpt": original,
        "proposed_text": proposed, "reasoning": "synthetisch", "related_goae_codes": ["1"],
        "related_general_provisions": [],
    }


def _a_fake(updates):
    def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
        return {
            "updates": updates,
            "requirement_gaps": [{"thema": "Lücke"}],
            "requirement_assessment": [{"id": "VG-01"}],
            "usage": {"estimated_cost_usd": 0.5, "elapsed_seconds": 2.0},
            "profiler_usage": {"input_tokens": 1},
            "updater_usage": {"input_tokens": 2},
            "profiled_codes": ["1"],
            "profiled_concepts": ["Beratung"],
        }
    return fake


def _a_docx_bytes():
    import io

    import docx

    d = docx.Document()
    for line in _A_TEXT.split("\n"):
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _analyzed(with_requirements=True):
    """Dokument speichern und mit Fake-Analyse analysieren: ein gültiger, ein verworfener Vorschlag."""
    from goae import service
    from goae.avb.avb_requirements import Requirement

    document_id = service.store_document("avb.docx", _a_docx_bytes())
    doc = service.load_document(document_id)
    updates = [
        _a_update("§ 2.1", "§ 2.1", "nach GoÄ in der bisherigen Fassung", "nach GoÄ in der neuen Fassung"),
        _a_update("§ 4.1", "§ 4.1", "erfundenes Zitat, das nicht im Text steht", "egal"),
    ]
    reqs = [Requirement(id="VG-01", title="Titel", text="Text", source="Quelle.docx")] if with_requirements else []
    result = service.analyze_document(doc, "OLD", "NEW", requirements=reqs,
                                      requirement_sources=["Quelle.docx"] if reqs else [],
                                      analyze_fn=_a_fake(updates))
    return document_id, result


def test_ac_pers_02_proposals_keep_valid_and_rejected_status(pipeline_env):
    from goae import service

    document_id, result = _analyzed()
    assert [u.valid for u in result["proposals"]] == [True, False]
    analysis_id = service.save_analysis(document_id, result)
    loaded = service.load_analysis(analysis_id)
    assert [u.valid for u in loaded["proposals"]] == [True, False]
    assert loaded["proposals"] == result["proposals"]
    assert all(type(u).__name__ == "ValidatedUpdate" for u in loaded["proposals"])


def test_ac_pers_02_loaded_proposals_match_revalidation(pipeline_env):
    from goae import service
    from goae.avb.avb_updater import validate_avb_updates
    from goae.core import store

    document_id, result = _analyzed()
    analysis_id = service.save_analysis(document_id, result)
    store.reset()
    loaded = service.load_analysis(analysis_id)
    assert loaded["proposals"] == validate_avb_updates(loaded["text"], loaded["updates"])
    valid, rejected = service.split_proposals(loaded)
    assert valid == [u for u in loaded["proposals"] if u.valid]
    assert rejected == [u for u in loaded["proposals"] if not u.valid]
    assert len(valid) == 1 and len(rejected) == 1


def test_ac_pers_02_load_analysis_returns_snapshot_without_revalidation(pipeline_env):
    import dataclasses

    from goae import service

    document_id, result = _analyzed()
    # gespeicherte Flags weichen bewusst von der Neuvalidierung ab
    result["proposals"] = [dataclasses.replace(u, valid=not u.valid) for u in result["proposals"]]
    analysis_id = service.save_analysis(document_id, result)
    loaded = service.load_analysis(analysis_id)
    assert [u.valid for u in loaded["proposals"]] == [False, True]  # Snapshot, nicht neu validiert
    valid, rejected = service.split_proposals(loaded)  # folgt der Neuvalidierung
    assert [u.clause_reference for u in valid] == ["§ 2.1"]
    assert [u.clause_reference for u in rejected] == ["§ 4.1"]
    assert "Snapshot" in service.load_analysis.__doc__


def test_ac_pers_02_versions_and_model_from_columns_only(pipeline_env):
    from goae import service
    from goae.core import store

    document_id, result = _analyzed()
    result["version_old"], result["version_new"], result["model"] = "V-A", "V-B", "modell-x"
    analysis_id = service.save_analysis(document_id, result)
    row = store.get_analysis(analysis_id)
    assert not {"version_old", "version_new", "model"} & set(row["payload"])
    assert (row["version_old"], row["version_new"], row["model"]) == ("V-A", "V-B", "modell-x")
    loaded = service.load_analysis(analysis_id)
    assert (loaded["version_old"], loaded["version_new"], loaded["model"]) == ("V-A", "V-B", "modell-x")


def test_ac_pers_02_payload_has_no_text_and_no_raw_bytes(pipeline_env):
    from goae import service
    from goae.core import store

    document_id, result = _analyzed()
    payload = store.get_analysis(service.save_analysis(document_id, result))["payload"]
    assert not {"text", "raw_bytes", "name"} & set(payload)
    assert "Erstattung erfolgt" not in str(payload)


@pytest.mark.parametrize("key, value_factory", [
    ("usage", lambda marker: {"bad": object(), "marker": marker}),
    ("profiled_codes", lambda marker: [float("nan")]),
])
def test_ac_pers_02_serialization_error_names_only_key(pipeline_env, key, value_factory):
    from goae import service

    marker = "Geheim" + "Marker" + "4711"

    class Unserializable:
        def __repr__(self):
            return marker

        __str__ = __repr__

    document_id, result = _analyzed()
    result[key] = value_factory(marker)
    if key == "usage":
        result[key]["bad"] = Unserializable()
    with pytest.raises(ValueError) as info:
        service.save_analysis(document_id, result)
    text = str(info.value) + repr(info.value)
    assert key in text and marker not in text and "nan" not in text.lower()
    assert info.value.__cause__ is None and info.value.__context__ is None


def test_ac_pers_02_save_analysis_without_proposals_names_only_key(pipeline_env):
    from goae import service

    document_id, result = _analyzed()
    del result["proposals"]
    with pytest.raises(ValueError) as info:
        service.save_analysis(document_id, result)
    assert "proposals" in str(info.value)
    assert info.value.__cause__ is None and info.value.__context__ is None


def test_ac_pers_02_service_analyze_store_save_reload_equals_original(pipeline_env):
    from goae import service
    from goae.core import store

    document_id, result = _analyzed()
    analysis_id = service.save_analysis(document_id, result)
    store.reset()
    loaded = service.load_analysis(analysis_id)
    assert loaded == result
    for key in ("proposals", "requirements", "usage", "version_old", "version_new", "model"):
        assert loaded[key] == result[key]
    assert (loaded["version_old"], loaded["version_new"]) == ("OLD", "NEW")
    assert service.split_proposals(loaded) == service.split_proposals(result)
