"""Architektur- und Rauchtests der Oberflaeche (GO-4). Nur synthetische Daten, kein Modellaufruf."""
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
    """Fake-Analyse in avb_updater (heutiger Importweg der app.py) und in goae.service (spaeter)."""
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
# Rauchtest der Oberflaeche: Ergebnisanzeige, Export, Golden-Test-Set (Task 4)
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


def test_ac_svc_05_smoke_protocol_failure_keeps_three_downloads(monkeypatch, smoke_env):
    from goae import service
    from goae.avb import avb_updater

    def failing_protocol(*args, **kwargs):
        raise RuntimeError("synthetischer Protokollfehler")

    monkeypatch.setattr(avb_updater, "build_change_protocol_docx", failing_protocol)
    # In goae.service existiert die Funktion erst ab Task 6, daher raising=False.
    monkeypatch.setattr(service, "build_change_protocol_docx", failing_protocol, raising=False)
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
