"""Architektur- und Rauchtests der Oberflaeche (GO-4). Nur synthetische Daten, kein Modellaufruf."""
import ast
import io
import json
from pathlib import Path

import docx
import pytest
from streamlit.testing.v1 import AppTest

from goae.avb.avb_requirements import Requirement

FAKE_KEY = "sk-" + "ant-" + "x" * 30
ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "src" / "goae" / "ui" / "app.py"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

TEXT = (
    "§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
    "§ 4.1 Leistungen werden nach Ziffer 1 erstattet."
)


# ---------------------------------------------------------------------------
# Rauchtest der Oberflaeche (AppTest)
# ---------------------------------------------------------------------------
def _boom(*args, **kwargs):
    raise AssertionError("Echter Modell- oder Client-Aufruf in einem Test")


def _docx_bytes():
    d = docx.Document()
    for p in TEXT.split("\n"):
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _update(clause, section, original, proposed):
    return {
        "clause_reference": clause,
        "document_section": section,
        "original_excerpt": original,
        "proposed_text": proposed,
        "reasoning": "synthetisch",
        "related_goae_codes": ["1"],
        "related_general_provisions": [],
    }


@pytest.fixture
def smoke_env(monkeypatch, make_db, isolated_llm_log, fresh_provisions_cache):
    """Gemeinsame Umgebung der AppTest-Rauchtests: isolierte DB (A_OLD/B_NEW), Log in tmp,
    Fake-Schluessel, kein .env-Laden, kein Client-Bau."""
    import anthropic

    import goae.config
    from goae import service

    make_db("A_OLD", [("1", "Beratung, auch telefonisch", 10.0, "B"), ("2", "Untersuchung", 12.0, "B")])
    make_db("B_NEW", [("1", "Beratung, auch telefonisch oder digital", 11.0, "B"),
                      ("2", "Untersuchung", 12.0, "B")])
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setattr(goae.config, "load_env", lambda: None)
    monkeypatch.setattr(anthropic, "Anthropic", _boom)
    monkeypatch.setattr(service, "analyze_avb_agentic", _boom)
    return isolated_llm_log


def _install_fake(monkeypatch, fake):
    """Fake-Analyse in avb_updater und in goae.service (Importweg der Analyse)."""
    from goae import service
    from goae.avb import avb_updater

    monkeypatch.setattr(avb_updater, "analyze_avb_agentic", fake)
    monkeypatch.setattr(service, "analyze_avb_agentic", fake)


def _start_analysis():
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.query_params["view"] = "avb"
    at.session_state["requirements"] = [
        Requirement(id="VG-01", title="Telefonische Beratung", text="Beratung telefonisch erstatten.",
                    source="Vorgaben_Test.docx")
    ]
    at.run()
    assert not at.exception
    at.file_uploader[0].set_value(("Test_AVB.docx", _docx_bytes(), DOCX_MIME))
    at.run()
    assert not at.exception
    (button,) = [b for b in at.button if "GoÄ-Reform-Analyse starten" in b.label]
    button.click()
    at.run()
    return at


def _metric(at, part):
    (value,) = [m.value for m in at.metric if part in m.label]
    return value


def test_ac_svc_05_smoke_upload_and_analysis_show_results_and_log(monkeypatch, smoke_env):
    seen = []

    def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
        seen.append({"api_key": api_key, "requirements_block": requirements_block})
        if on_profiler_done:
            on_profiler_done(["1"], ["Beratung"])
        return {
            "updates": [
                _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", "Leistungen werden nach neuer GoÄ erstattet."),
                _update("§ 2.1", "2.1", "Dieses Zitat steht nirgends.", "Neu."),
            ],
            "requirement_gaps": [],
            "requirement_assessment": [],
            "usage": {"estimated_cost_usd": 0.5, "elapsed_seconds": 2.0},
            "profiler_usage": {"input_tokens": 1},
            "updater_usage": {"input_tokens": 2},
            "profiled_codes": ["1"],
            "profiled_concepts": ["Beratung"],
        }

    _install_fake(monkeypatch, fake)
    at = _start_analysis()

    assert not at.exception
    assert _metric(at, "Validiert, freigebbar") == "1"
    assert _metric(at, "Verworfen (Quality Check)") == "1"
    assert not [e for e in at.error if "Fehler beim API-Call" in e.value]
    (call,) = seen
    assert call["api_key"] == FAKE_KEY
    assert "VG-01" in call["requirements_block"]

    records = [json.loads(l) for l in smoke_env.LOG_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    validation = [r for r in records if r.get("run_name") == "GoÄ-Analyse" and r.get("event") == "validation"]
    assert len(validation) == 1
    assert [p["valid"] for p in validation[0]["data"]["proposals"]] == [True, False]
    assert FAKE_KEY not in smoke_env.LOG_FILE.read_text(encoding="utf-8")


def test_ac_svc_05_smoke_failing_analysis_shows_api_error(monkeypatch, smoke_env):
    def failing(*args, **kwargs):
        raise RuntimeError("synthetischer Ausfall")

    _install_fake(monkeypatch, failing)
    at = _start_analysis()

    assert not at.exception
    assert [e for e in at.error if "Fehler beim API-Call" in e.value]
    assert not [m for m in at.metric if "Validiert, freigebbar" in m.label]


# ---------------------------------------------------------------------------
# Rauchtest der Oberflaeche: Ergebnisanzeige, Export, Golden-Test-Set
# Das Ergebnis wird von Hand in session_state gelegt, nicht ueber den Service.
# ---------------------------------------------------------------------------
RESULT_NAME = "Ergebnis_AVB.docx"
RESULT_TEXT = (
    "§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
    "§ 3.1 Fuer Ziffer 2 gilt die Untersuchung.\n"
    "§ 4.1 Leistungen werden nach Ziffer 1 erstattet."
)


def _result_docx_bytes():
    d = docx.Document()
    for p in RESULT_TEXT.split("\n"):
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _hand_made_result():
    valid = _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.",
                    "Leistungen werden nach neuer GoÄ erstattet.")
    valid["applied_requirements"] = ["VG-01"]
    invalid = _update("§ 2.1", "2.1", "Dieses Zitat steht nirgends.", "Neu.")
    return {
        "name": RESULT_NAME,
        "text": RESULT_TEXT,
        "updates": [valid, invalid],
        "usage": {"estimated_cost_usd": 0.5, "elapsed_seconds": 2.0},
        "profiler_usage": None,
        "updater_usage": None,
        "profiled_codes": None,
        "profiled_concepts": None,
        "raw_bytes": _result_docx_bytes(),
        "requirements": [
            Requirement(id="VG-01", title="Telefonische Beratung", text="Beratung telefonisch erstatten.",
                        source="Vorgaben_Test.docx"),
            Requirement(id="VG-02", title="Pauschalen", text="Pauschalen beibehalten.",
                        source="Vorgaben_Test.docx"),
        ],
        "requirement_sources": ["Vorgaben_Test.docx"],
        "requirement_gaps": [],
        "requirement_assessment": [
            {"requirement_id": "VG-01", "status": "angewendet", "comment": "ok"},
            {"requirement_id": "VG-02", "status": "widerspruch_zur_neuen_goae", "comment": "synthetischer Konflikt"},
        ],
        "version_old": "A_OLD",
        "version_new": "B_NEW",
        "model": "synthetisch",
    }


def _results_app(applied=True):
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.query_params["view"] = "avb"
    at.session_state["avb_results"] = [_hand_made_result()]
    if applied:
        at.session_state[f"applied_{RESULT_NAME}"] = True
    at.run()
    return at


def _download_keys(at):
    return {b.key for b in at.get("download_button")}


def test_ac_svc_05_smoke_avb_tab_renders_results_and_downloads(smoke_env):
    at = _results_app()

    assert not at.exception
    assert _metric(at, "Validiert, freigebbar") == "1"
    assert _metric(at, "Verworfen (Quality Check)") == "1"
    assert [w for w in at.warning if "nicht adressiert" in w.value]
    assert _metric(at, "Vorgaben angewendet") == "1 / 2"
    assert _metric(at, "Widerspruch zur neuen GoÄ") == "1"
    assert len(at.dataframe[0].value) == 2
    assert _download_keys(at) == {
        f"dl_tracked_{RESULT_NAME}", f"dl_inplace_clean_{RESULT_NAME}",
        f"dl_inplace_marked_{RESULT_NAME}", f"dl_protocol_{RESULT_NAME}",
    }
    assert [s for s in at.success if "Änderung(en) wurden" in s.value]
    assert not [e for e in at.error if "Stiltreuer Export fehlgeschlagen" in e.value]


def test_ac_svc_05_smoke_each_download_button_carries_its_own_export_bytes(monkeypatch, smoke_env):
    """Jeder Download-Button liefert die Bytes des passenden ExportFiles-Felds (nicht nur den Key)."""
    from dataclasses import replace

    from streamlit.delta_generator import DeltaGenerator

    from goae import service

    real_export = service.export_document

    def marked_export(*args, **kwargs):
        files = real_export(*args, **kwargs)
        return replace(files, tracked=b"BYTES-TRACKED", clean=b"BYTES-CLEAN", marked=b"BYTES-MARKED",
                       protocol=b"BYTES-PROTOCOL")

    captured = {}
    real_download = DeltaGenerator.download_button

    def recording_download(self, label, data=None, *args, **kwargs):
        captured[kwargs.get("key")] = (data, kwargs.get("file_name"))
        return real_download(self, label, data, *args, **kwargs)

    monkeypatch.setattr(service, "export_document", marked_export)
    monkeypatch.setattr(DeltaGenerator, "download_button", recording_download)
    at = _results_app()

    assert not at.exception
    stem = Path(RESULT_NAME).stem
    assert captured == {
        f"dl_tracked_{RESULT_NAME}": (b"BYTES-TRACKED", f"{stem}_Aenderungsverfolgung.docx"),
        f"dl_inplace_clean_{RESULT_NAME}": (b"BYTES-CLEAN", f"{stem}_stiltreu_bereinigt.docx"),
        f"dl_inplace_marked_{RESULT_NAME}": (b"BYTES-MARKED", f"{stem}_stiltreu_markiert.docx"),
        f"dl_protocol_{RESULT_NAME}": (b"BYTES-PROTOCOL", f"{stem}_Aenderungsprotokoll.docx"),
    }


def test_ac_svc_05_smoke_protocol_failure_keeps_three_downloads(monkeypatch, smoke_env):
    from goae import service
    from goae.avb import avb_updater

    def failing_protocol(*args, **kwargs):
        raise RuntimeError("synthetischer Protokollfehler")

    monkeypatch.setattr(avb_updater, "build_change_protocol_docx", failing_protocol)
    monkeypatch.setattr(service, "build_change_protocol_docx", failing_protocol)
    at = _results_app()

    assert not at.exception
    assert _download_keys(at) == {
        f"dl_tracked_{RESULT_NAME}", f"dl_inplace_clean_{RESULT_NAME}", f"dl_inplace_marked_{RESULT_NAME}",
    }
    assert [e for e in at.error if "Stiltreuer Export fehlgeschlagen" in e.value]
    assert not [s for s in at.success if "Änderung(en) wurden" in s.value]


def test_ac_svc_05_smoke_golden_expander_reports_unloadable_case(monkeypatch, tmp_path, smoke_env):
    import goae.config

    golden = tmp_path / "golden_synthetisch.json"
    golden.write_text(json.dumps({
        "_disclaimer": "Synthetischer Hinweis",
        "cases": [{"document": "Fehlt_AVB.docx", "file_path": "tmp_nicht_vorhanden/Fehlt_AVB.docx",
                   "note": "synthetisch"}],
    }), encoding="utf-8")
    monkeypatch.setattr(goae.config, "GOLDEN_TEST_PATH", golden)
    at = _results_app(applied=False)
    assert not at.exception

    at.button(key="gt_run").click()
    at.run()

    assert not at.exception
    errors = [e.value for e in at.error]
    assert any("nicht laden" in e and "Fehlt_AVB.docx" in e for e in errors)
    assert _metric(at, "Bestanden") == "0 / 0"


def test_ac_svc_05_smoke_protocol_failure_without_message_keeps_three_downloads(monkeypatch, smoke_env):
    from goae import service

    def silent_protocol(*args, **kwargs):
        raise ValueError()

    monkeypatch.setattr(service, "build_change_protocol_docx", silent_protocol)
    at = _results_app()

    assert not at.exception
    assert _download_keys(at) == {
        f"dl_tracked_{RESULT_NAME}", f"dl_inplace_clean_{RESULT_NAME}", f"dl_inplace_marked_{RESULT_NAME}",
    }
    assert [e for e in at.error if "Stiltreuer Export fehlgeschlagen" in e.value and "ValueError" in e.value]


def test_ac_svc_05_smoke_golden_expander_reports_passed_case(monkeypatch, tmp_path, smoke_env):
    import goae.config

    (tmp_path / "Fall_A.docx").write_bytes(_docx_bytes())
    golden = tmp_path / "golden_synthetisch.json"
    golden.write_text(json.dumps({
        "_disclaimer": "Synthetischer Hinweis",
        "cases": [{"document": "Fall_A.docx", "file_path": "Fall_A.docx", "note": "synthetisch",
                   "expected_min_updates": 1}],
    }), encoding="utf-8")
    monkeypatch.setattr(goae.config, "GOLDEN_TEST_PATH", golden)
    monkeypatch.setattr(goae.config, "ROOT", tmp_path)

    def fake(avb_text, version_old, version_new, api_key=None, **kwargs):
        assert api_key == FAKE_KEY
        return {"updates": [_update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", "Neu")],
                "usage": {"estimated_cost_usd": 0.25, "elapsed_seconds": 1.5}}

    _install_fake(monkeypatch, fake)
    at = _results_app(applied=False)
    assert not at.exception

    at.button(key="gt_run").click()
    at.run()

    assert not at.exception
    assert _metric(at, "Bestanden") == "1 / 1"
    assert _metric(at, "Gesamtkosten") == "$0.2500"
    assert not [e for e in at.error if "nicht laden" in e.value]


def test_ac_svc_05_smoke_unreadable_upload_shows_error_and_no_analysis(smoke_env):
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.query_params["view"] = "avb"
    at.run()
    assert not at.exception
    at.file_uploader[0].set_value(("Kaputt.docx", b"das ist kein docx", DOCX_MIME))
    at.run()

    assert not at.exception
    assert [e for e in at.error if "Kaputt.docx" in e.value and "konnte nicht gelesen werden" in e.value]
    assert not [b for b in at.button if "GoÄ-Reform-Analyse starten" in b.label]


# ---------------------------------------------------------------------------
# Architektur: Oberflaeche importiert aus goae.avb nur Allowlist (AST)
# ---------------------------------------------------------------------------
UI_DIR = ROOT / "src" / "goae" / "ui"

# (Modul, Name). Fest, keine Platzhalter.
ALLOWED_AVB_IMPORTS = {
    # Anzeige-Helfer und Funktionen des Richtlinien-Reiters (keine Analyse-, Pruef- oder Exportfunktionen)
    ("goae.avb.avb_updater", "goae_basis_labels"),
    ("goae.avb.avb_updater", "get_provision_by_topic"),
    ("goae.avb.avb_requirements", "STATUS_LABELS"),
    ("goae.avb.avb_requirements", "ORIGIN_LABELS"),
    ("goae.avb.avb_requirements", "REVIEW_STATUS_LABELS"),
    ("goae.avb.avb_requirements", "extract_requirements_text"),
    ("goae.avb.avb_requirements", "parse_requirements"),
    ("goae.avb.avb_requirements", "merge_requirement_sets"),
    ("goae.avb.avb_requirements", "make_new_requirement"),
    ("goae.avb.avb_requirements", "static_checks"),
    ("goae.avb.avb_requirements", "review_requirements_llm"),
    ("goae.avb.avb_requirements", "build_requirements_docx"),
}


def _ui_modules():
    return sorted(UI_DIR.glob("*.py"))


def _resolve_relative(path: Path, node: ast.ImportFrom) -> str:
    """Loest einen relativen Import gegen das Paket goae.ui auf."""
    parts = ["goae", "ui"]
    base = parts[: len(parts) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def _is_avb(module: str) -> bool:
    return module == "goae.avb" or module.startswith("goae.avb.")


def _collect_ui_imports():
    """Liefert (erfasste avb-Importe als (Datei, Modul, Name), Verstoesse als Texte)."""
    found, violations = [], []
    for path in _ui_modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == "goae":
                        violations.append(f"{path.name}:{node.lineno} bare 'import goae'")
                    elif _is_avb(a.name):
                        found.append((path.name, a.name, None, node.lineno))
            elif isinstance(node, ast.ImportFrom):
                module = _resolve_relative(path, node) if node.level else (node.module or "")
                names = [a.name for a in node.names]
                if module == "goae" and ("avb" in names or "*" in names):
                    violations.append(f"{path.name}:{node.lineno} 'from goae import avb'")
                elif _is_avb(module):
                    for n in names:
                        found.append((path.name, module, n, node.lineno))
            elif isinstance(node, ast.Call):
                fn = node.func
                fname = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if fname in ("import_module", "__import__") and node.args:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and \
                            (arg.value == "goae" or _is_avb(arg.value)):
                        violations.append(f"{path.name}:{node.lineno} dynamischer Import {arg.value!r}")
    return found, violations


def test_ac_svc_05_ui_imports_from_avb_only_allowlisted_names():
    found, _ = _collect_ui_imports()
    not_allowed = [
        f"{f}:{line} from {mod} import {name}" if name else f"{f}:{line} import {mod}"
        for f, mod, name, line in found
        if (mod, name) not in ALLOWED_AVB_IMPORTS
    ]
    assert not not_allowed, "Nicht erlaubte Importe aus goae.avb in goae.ui: " + "; ".join(not_allowed)


def test_ac_svc_05_ui_has_no_module_or_dynamic_imports_of_avb():
    _, violations = _collect_ui_imports()
    assert not violations, "; ".join(violations)


def test_ac_svc_05_ui_imports_goae_service():
    tree = ast.parse((UI_DIR / "app.py").read_text(encoding="utf-8"))
    imported = any(
        (isinstance(n, ast.ImportFrom) and n.module == "goae" and any(a.name == "service" for a in n.names))
        or (isinstance(n, ast.ImportFrom) and n.module == "goae.service")
        or (isinstance(n, ast.Import) and any(a.name == "goae.service" for a in n.names))
        for n in ast.walk(tree)
    )
    assert imported, "app.py muss goae.service importieren"


def test_ac_svc_05_allowlist_detector_catches_all_forms(tmp_path, monkeypatch):
    """Gegenprobe: Der Detektor erfasst alle verbotenen Importformen."""
    import sys
    mod = sys.modules[__name__]
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "x.py").write_text(
        "import goae\n"
        "import goae.avb.avb_updater as u\n"
        "from goae import avb\n"
        "from goae.avb import avb_updater\n"
        "from goae.avb.avb_updater import analyze_avb_agentic\n"
        "import importlib\n"
        "importlib.import_module('goae.avb.avb_updater')\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "UI_DIR", ui)
    found, violations = _collect_ui_imports()
    assert len(violations) == 3
    assert {(m, n) for _, m, n, _ in found} == {
        ("goae.avb.avb_updater", None), ("goae.avb", "avb_updater"),
        ("goae.avb.avb_updater", "analyze_avb_agentic"),
    }


# ---------------------------------------------------------------------------
# Architektur: Oberflaeche nutzt aus goae.service nur die oeffentlichen Namen (AST)
# ---------------------------------------------------------------------------
PUBLIC_SERVICE_NAMES = {
    "read_document", "analyze_document", "split_proposals", "check_document", "export_document",
    "run_golden_test_set", "DocumentChecks", "ExportFiles",
}
# Ausnahme: toter Code beim Analysestart (vom Intent Owner belassen), nutzt die Reform-Zusammenfassung.
SERVICE_UI_EXCEPTIONS = {"build_goae_reform_summary"}
UI_ALLOWED_SERVICE_NAMES = PUBLIC_SERVICE_NAMES | SERVICE_UI_EXCEPTIONS


def _collect_service_usage(ui_dir):
    """Liefert (genutzte Service-Namen als (Datei, Zeile, Name), Verstoesse als Texte).

    Erfasst `from goae.service import X`, `from goae import service as s` samt Attributzugriff `s.X`,
    `import goae.service as s` samt `s.X`, `getattr(s, "X")` und `from goae.service import *`.
    """
    used, violations = [], []
    for path in sorted(Path(ui_dir).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        aliases = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = _resolve_relative(path, node) if node.level else (node.module or "")
                if module == "goae.service":
                    for a in node.names:
                        if a.name == "*":
                            violations.append(f"{path.name}:{node.lineno} from goae.service import *")
                        else:
                            used.append((path.name, node.lineno, a.name))
                elif module == "goae":
                    for a in node.names:
                        if a.name == "service":
                            aliases.add(a.asname or a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.name == "goae.service":
                        if a.asname:
                            aliases.add(a.asname)
                        else:
                            violations.append(f"{path.name}:{node.lineno} import goae.service ohne Alias")
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
                used.append((path.name, node.lineno, node.attr))
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
                    and len(node.args) >= 2 and isinstance(node.args[0], ast.Name) and node.args[0].id in aliases:
                arg = node.args[1]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    used.append((path.name, node.lineno, arg.value))
                else:
                    violations.append(f"{path.name}:{node.lineno} getattr auf goae.service mit dynamischem Namen")
    return used, violations


def _not_allowed_service_usage(ui_dir):
    used, violations = _collect_service_usage(ui_dir)
    bad = [f"{f}:{line} goae.service.{name}" for f, line, name in used if name not in UI_ALLOWED_SERVICE_NAMES]
    return bad + violations


def test_ac_svc_05_ui_uses_only_public_service_names():
    bad = _not_allowed_service_usage(UI_DIR)
    assert not bad, "Nicht erlaubte Nutzung von goae.service in goae.ui: " + "; ".join(bad)


def test_ac_svc_05_ui_actually_uses_service_names():
    """Absicherung des Detektors gegen Leerlauf: die bekannten Aufrufe der Oberflaeche werden erfasst."""
    used, _ = _collect_service_usage(UI_DIR)
    assert {n for _, _, n in used} >= {"read_document", "analyze_document", "split_proposals",
                                       "check_document", "export_document", "run_golden_test_set"}


def test_ac_svc_05_service_all_lists_exactly_the_allowed_names():
    from goae import service
    assert set(service.__all__) == UI_ALLOWED_SERVICE_NAMES
    for name in service.__all__:
        assert hasattr(service, name)


def test_ac_svc_05_service_usage_detector_catches_reexport_bypass(tmp_path):
    """Gegenprobe: Umgehung ueber Re-Exporte der Service-Schicht wird in allen Formen erkannt."""
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "a.py").write_text(
        "from goae.service import check_coverage\n"
        "from goae.service import read_document\n"
        "from goae import service\n"
        "service.apply_updates_docx_inplace(b'', [])\n"
        "service.export_document()\n"
        "getattr(service, 'extract_docx_text')\n",
        encoding="utf-8",
    )
    (ui / "b.py").write_text(
        "import goae.service as svc\n"
        "svc.validate_avb_updates\n"
        "from goae.service import *\n"
        "import goae.service\n",
        encoding="utf-8",
    )
    bad = _not_allowed_service_usage(ui)
    joined = "\n".join(bad)
    for name in ("check_coverage", "apply_updates_docx_inplace", "extract_docx_text", "validate_avb_updates"):
        assert f"goae.service.{name}" in joined
    assert "import *" in joined and "ohne Alias" in joined
    assert "read_document" not in joined and "export_document" not in joined


# ---------------------------------------------------------------------------
# Rauchtest der Oberflaeche, Runde 2: Argumente der Service-Nahtstellen (GO-4, Fix 2)
# Die Wrapper schneiden nur mit und rufen die echte Funktion auf.
# ---------------------------------------------------------------------------
AI_21 = "Neuer KI-Text Alpha."
AI_41 = "Neuer KI-Text Beta."
HITL_41 = "Eigene HITL-Formulierung Gamma."


def _two_valid_result():
    """Zwei gueltige Vorschlaege (§ 2.1, § 4.1) und ein verworfener (§ 9)."""
    result = _hand_made_result()
    result["updates"] = [
        _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", AI_41),
        _update("§ 2.1", "2.1", "Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.", AI_21),
        _update("§ 9", "9", "Dieses Zitat steht nirgends.", "Neu."),
    ]
    result["updates"][0]["applied_requirements"] = ["VG-01"]
    return result


def _app_with_result(result, state=None):
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.query_params["view"] = "avb"
    at.session_state["avb_results"] = [result]
    at.session_state[f"applied_{result['name']}"] = True
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def test_ac_svc_05_smoke_export_receives_selection_hitl_text_originals_and_requirement_check(monkeypatch, smoke_env):
    """Argumente von service.export_document: Auswahl, HITL-Text, KI-Originale, Vorgabenpruefung."""
    from goae import service

    real_export = service.export_document
    calls = []

    def recording_export(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return real_export(*args, **kwargs)

    monkeypatch.setattr(service, "export_document", recording_export)
    result = _two_valid_result()
    # Sortiert: Index 0 = § 2.1 (abgewaehlt), Index 1 = § 4.1 (HITL-Text).
    at = _app_with_result(result, {
        f"approve_{RESULT_NAME}_0": False,
        f"edit_{RESULT_NAME}_1": f"  {HITL_41}  ",
    })

    assert not at.exception
    assert calls
    assert not calls[-1]["kwargs"]
    got_result, selected, originals, requirement_check = calls[-1]["args"]
    assert got_result["name"] == RESULT_NAME
    assert [(u.clause_reference, u.proposed_text) for u in selected] == [("§ 4.1", HITL_41)]
    assert originals == [AI_41]
    assert {c.requirement.id for c in requirement_check["checks"]} == {"VG-01", "VG-02"}
    assert _download_keys(at) >= {f"dl_protocol_{RESULT_NAME}"}


def test_ac_svc_05_smoke_export_without_deselection_gets_all_valid_in_clause_order(monkeypatch, smoke_env):
    """Ohne Abwahl und ohne Aenderung: beide gueltigen Vorschlaege, KI-Text gleich Endtext, § 2.1 vor § 4.1."""
    from goae import service

    real_export = service.export_document
    calls = []
    monkeypatch.setattr(service, "export_document",
                        lambda *a, **k: (calls.append(a), real_export(*a, **k))[1])
    at = _app_with_result(_two_valid_result())

    assert not at.exception
    _, selected, originals, _ = calls[-1]
    assert [(u.clause_reference, u.proposed_text) for u in selected] == [("§ 2.1", AI_21), ("§ 4.1", AI_41)]
    assert originals == [AI_21, AI_41]


def test_ac_svc_05_smoke_warning_expander_lists_quote_missing_in_docx(smoke_env):
    """Zitat steht im erkannten Text, aber nicht im docx: Warnungs-Expander mit der Klausel."""
    result = _hand_made_result()
    result["text"] = RESULT_TEXT + "\n§ 5.1 Zusatzklausel nur im Text."
    result["updates"] = [
        _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", AI_41),
        _update("§ 5.1", "5.1", "Zusatzklausel nur im Text.", "Neu."),
    ]
    at = _app_with_result(result)

    assert not at.exception
    (expander,) = [e for e in at.expander if "nicht stiltreu übernehmbar" in e.label]
    assert expander.label.startswith("⚠️ 1 Klausel(n)")
    assert any("§ 5.1" in c.value for c in expander.caption)
    assert [s for s in at.success if "Änderung(en) wurden" in s.value]


def test_ac_svc_05_smoke_no_warning_expander_without_warnings(smoke_env):
    at = _results_app()
    assert not at.exception
    assert not [e for e in at.expander if "nicht stiltreu übernehmbar" in e.label]


def test_ac_svc_05_smoke_check_document_gets_versions_in_order(monkeypatch, smoke_env):
    from goae import service

    real_check = service.check_document
    calls = []
    monkeypatch.setattr(service, "check_document",
                        lambda *a, **k: (calls.append((a, k)), real_check(*a, **k))[1])
    at = _results_app()

    assert not at.exception
    assert calls
    for args, kwargs in calls:
        assert args[0]["name"] == RESULT_NAME
        assert args[1:] == ("A_OLD", "B_NEW") and not kwargs


def test_ac_svc_05_smoke_analysis_passes_versions_sources_and_profiler_callback(monkeypatch, smoke_env):
    seen = []

    def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
        seen.append({"versions": (version_old, version_new), "callback": on_profiler_done})
        on_profiler_done(["1"], ["Beratung"])
        return {"updates": [], "requirement_gaps": [], "requirement_assessment": [], "usage": {}}

    _install_fake(monkeypatch, fake)
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.query_params["view"] = "avb"
    at.session_state["requirements"] = [
        Requirement(id="VG-01", title="Telefonische Beratung", text="Beratung telefonisch erstatten.",
                    source="Vorgaben_Test.docx")
    ]
    at.session_state["requirement_sources"] = ["Vorgaben_Test.docx"]
    at.run()
    at.file_uploader[0].set_value(("Test_AVB.docx", _docx_bytes(), DOCX_MIME))
    at.run()
    (button,) = [b for b in at.button if "GoÄ-Reform-Analyse starten" in b.label]
    button.click()
    at.run()

    assert not at.exception
    assert not [e for e in at.error if "Fehler beim API-Call" in e.value]
    (call,) = seen
    assert call["versions"] == ("A_OLD", "B_NEW")
    assert callable(call["callback"])
    records = [json.loads(l) for l in smoke_env.LOG_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
    runs = [r for r in records if r.get("run_name") == "GoÄ-Analyse"]
    assert runs and "Vorgaben_Test.docx" in runs[0]["run_context"]["requirements"]


def _golden_app(monkeypatch, tmp_path, cases, files=()):
    import goae.config

    for name in files:
        (tmp_path / name).write_bytes(_docx_bytes())
    golden = tmp_path / "golden_synthetisch.json"
    golden.write_text(json.dumps({"_disclaimer": "Synthetischer Hinweis", "cases": cases}), encoding="utf-8")
    monkeypatch.setattr(goae.config, "GOLDEN_TEST_PATH", golden)
    monkeypatch.setattr(goae.config, "ROOT", tmp_path)
    at = _results_app(applied=False)
    assert not at.exception
    return at


def test_ac_svc_05_smoke_golden_run_shows_total_duration_and_uses_versions_in_order(monkeypatch, tmp_path, smoke_env):
    from goae import service

    seen_versions, coverage_versions = [], []
    real_coverage = service.check_coverage

    def fake(avb_text, version_old, version_new, api_key=None, **kwargs):
        seen_versions.append((version_old, version_new))
        return {"updates": [_update("§ 4.1", "4.1", "x", "y")],
                "usage": {"estimated_cost_usd": 0.25, "elapsed_seconds": 1.5}}

    def recording_coverage(text, updates, version_old, version_new):
        if "§ 3.1" not in text:  # nur der Golden-Fall (RESULT_TEXT der Ergebnisansicht enthaelt § 3.1)
            coverage_versions.append((version_old, version_new))
        return real_coverage(text, updates, version_old, version_new)

    _install_fake(monkeypatch, fake)
    monkeypatch.setattr(service, "check_coverage", recording_coverage)
    at = _golden_app(monkeypatch, tmp_path, [{"document": "Fall_A.docx", "file_path": "Fall_A.docx",
                                              "note": "synthetisch"}], files=["Fall_A.docx"])
    seen_versions.clear()
    coverage_versions.clear()

    at.button(key="gt_run").click()
    at.run()

    assert not at.exception
    assert _metric(at, "Gesamtdauer") == "1.5s"
    assert seen_versions == [("A_OLD", "B_NEW")]
    assert coverage_versions == [("A_OLD", "B_NEW")]


def test_ac_svc_05_smoke_golden_unloadable_message_contains_error_reason(monkeypatch, tmp_path, smoke_env):
    at = _golden_app(monkeypatch, tmp_path, [{"document": "Fehlt_AVB.docx",
                                              "file_path": "tmp_nicht_vorhanden/Fehlt_AVB.docx",
                                              "note": "synthetisch"}])

    at.button(key="gt_run").click()
    at.run()

    assert not at.exception
    (message,) = [e.value for e in at.error if "nicht laden" in e.value]
    assert message.startswith("Konnte Fehlt_AVB.docx nicht laden: ")
    assert "tmp_nicht_vorhanden" in message.split("nicht laden: ", 1)[1]


# ---------------------------------------------------------------------------
# Architektur, Laufzeit: kein Objekt aus goae.avb ueber ein anderes goae.*-Modul (transitive Umgehung)
# Akzeptierte Grenze: erfasst werden `from goae.X import name`, `import goae.X as a` / `from goae import X`
# samt `a.name`. Nur Funktionen, Klassen und Module sind erkennbar (`__module__` / `__name__`),
# Konstanten nicht. Bewusste Verschleierung (vars(), __globals__, sys.modules) ist nicht abgedeckt.
# ---------------------------------------------------------------------------
def _runtime_goae_names(ui_dir):
    """Liefert (Datei, Zeile, "Modul.Name", Objekt) fuer alle Namen, die die UI aus goae.*-Modulen
    ausser goae.service und goae.avb.* bezieht (die beiden hat die AST-Pruefung)."""
    import importlib

    def skip(module):
        return not (module == "goae" or module.startswith("goae.")) or module == "goae.service" or _is_avb(module)

    found = []
    for path in sorted(Path(ui_dir).glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = _resolve_relative(path, node) if node.level else (node.module or "")
                if skip(module) and module != "goae":
                    continue
                for a in node.names:
                    if a.name == "*":
                        continue
                    try:
                        obj = getattr(importlib.import_module(module), a.name)
                    except AttributeError:
                        obj = importlib.import_module(f"{module}.{a.name}")
                    if isinstance(obj, type(importlib)) and not _is_avb(obj.__name__):
                        if not skip(obj.__name__):
                            aliases[a.asname or a.name] = obj
                    elif module != "goae":  # Funktion, Klasse, Konstante oder ein avb-Modul als Re-Export
                        found.append((path.name, node.lineno, f"{module}.{a.name}", obj))
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.asname and not skip(a.name):
                        aliases[a.asname] = importlib.import_module(a.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
                module = aliases[node.value.id]
                if hasattr(module, node.attr):
                    found.append((path.name, node.lineno, f"{module.__name__}.{node.attr}",
                                  getattr(module, node.attr)))
    return found


def _transitive_avb_objects(ui_dir):
    bad = []
    for fname, line, label, obj in _runtime_goae_names(ui_dir):
        if isinstance(obj, type(ast)):
            owner, origin = obj.__name__, (obj.__name__, None)
        else:
            owner = getattr(obj, "__module__", None)
            origin = (owner, getattr(obj, "__name__", None))
        if isinstance(owner, str) and _is_avb(owner) and origin not in ALLOWED_AVB_IMPORTS:
            bad.append(f"{fname}:{line} {label} stammt aus {owner}")
    return bad


def test_ac_svc_05_ui_gets_no_avb_objects_through_other_goae_modules():
    bad = _transitive_avb_objects(UI_DIR)
    assert not bad, "Objekte aus goae.avb ueber andere Module in goae.ui: " + "; ".join(bad)


def test_ac_svc_05_transitive_check_sees_the_real_ui_names():
    """Absicherung gegen Leerlauf: bekannte Namen und Modul-Aliase der UI werden aufgeloest."""
    labels = {label for _, _, label, _ in _runtime_goae_names(UI_DIR)}
    assert labels >= {"goae.core.db.list_versions", "goae.core.doc_convert.convert_doc_to_docx",
                      "goae.ui.diff_viewer.build_diff_html"}
    assert any(label.startswith("goae.core.llm_logger.") for label in labels)


def test_ac_svc_05_transitive_check_catches_reexport_through_other_module(tmp_path, monkeypatch):
    """Gegenprobe: synthetischer Re-Export aus goae.avb ueber goae.core.llm_logger wird gefunden."""
    from goae.avb import avb_coverage_check, avb_updater
    from goae.core import llm_logger

    monkeypatch.setattr(llm_logger, "check_coverage", avb_coverage_check.check_coverage, raising=False)
    monkeypatch.setattr(llm_logger, "avb_updater", avb_updater, raising=False)
    monkeypatch.setattr(llm_logger, "goae_basis_labels", avb_updater.goae_basis_labels, raising=False)
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "a.py").write_text("from goae.core.llm_logger import check_coverage\n", encoding="utf-8")
    (ui / "b.py").write_text("from goae.core.llm_logger import avb_updater\n", encoding="utf-8")
    (ui / "c.py").write_text("from goae.core import llm_logger as ll\nll.check_coverage\n", encoding="utf-8")
    (ui / "d.py").write_text("from goae.core.llm_logger import goae_basis_labels\n"
                             "from goae.core.db import list_versions\n", encoding="utf-8")
    bad = "\n".join(_transitive_avb_objects(ui))
    assert "a.py:1 goae.core.llm_logger.check_coverage stammt aus goae.avb.avb_coverage_check" in bad
    assert "b.py:1 goae.core.llm_logger.avb_updater stammt aus goae.avb.avb_updater" in bad
    assert "c.py:2 goae.core.llm_logger.check_coverage" in bad
    # erlaubter Name (Allowlist) und unverdaechtige Namen bleiben unbeanstandet
    assert "d.py" not in bad
