"""Tests fuer goae.service (GO-4). Nur synthetische Daten, keine Modellaufrufe, keine produktive DB."""
import io
import json

import docx
import pytest

from goae import service
from goae.avb.avb_requirements import Requirement

FAKE_KEY = "sk-" + "ant-" + "x" * 30

V_OLD, V_NEW = "OLD", "NEW"
TEXT = (
    "§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
    "§ 4.1 Leistungen werden nach Ziffer 1 erstattet."
)


def _boom(*args, **kwargs):
    raise AssertionError("Echter Modell- oder Client-Aufruf in einem Test")


@pytest.fixture(autouse=True)
def _isolation(monkeypatch, make_db, isolated_llm_log, fresh_provisions_cache):
    """DB leer (Seeding je Test), Log in tmp, Provisions-Cache frisch, Modellzugang gesperrt."""
    import anthropic

    monkeypatch.setattr(service, "analyze_avb_agentic", _boom)
    monkeypatch.setattr(anthropic, "Anthropic", _boom)
    return None


def _docx_bytes(paragraphs=(TEXT,)):
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _update(clause, section, original, proposed, **extra):
    return {
        "clause_reference": clause,
        "document_section": section,
        "original_excerpt": original,
        "proposed_text": proposed,
        "reasoning": "synthetisch",
        "related_goae_codes": ["1"],
        "related_general_provisions": [],
        **extra,
    }


def _fake_response(updates):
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


def _doc():
    return {"name": "Test_AVB.docx", "text": TEXT, "raw_bytes": b"x"}


def _fake(updates, calls=None):
    def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
        if calls is not None:
            calls.append({"api_key": api_key, "requirements_block": requirements_block,
                          "on_profiler_done": on_profiler_done})
        return _fake_response(updates)
    return fake


def _log_records(llm_logger):
    if not llm_logger.LOG_FILE.exists():
        return []
    return [json.loads(l) for l in llm_logger.LOG_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_ac_svc_02_read_document_returns_text_and_bytes():
    raw = _docx_bytes()
    doc = service.read_document("Test_AVB.docx", raw)
    assert doc["name"] == "Test_AVB.docx"
    assert "§ 4.1 Leistungen werden nach Ziffer 1 erstattet." in doc["text"]
    assert doc["raw_bytes"] == raw
    assert set(doc) == {"name", "text", "raw_bytes"}


def test_ac_svc_02_analysis_returns_proposals_marked_valid_or_rejected():
    updates = [
        _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", "Leistungen werden nach neuer GoÄ erstattet."),
        _update("§ 2.1", "2.1", "Dieses Zitat steht nirgends.", "Neu."),
    ]
    result = service.analyze_document(_doc(), V_OLD, V_NEW, analyze_fn=_fake(updates))
    assert [p.valid for p in result["proposals"]] == [True, False]
    assert result["updates"] == updates
    assert set(result) == {
        "name", "text", "updates", "usage", "profiler_usage", "updater_usage", "profiled_codes",
        "profiled_concepts", "raw_bytes", "requirements", "requirement_sources", "requirement_gaps",
        "requirement_assessment", "version_old", "version_new", "model", "proposals",
    }
    assert result["version_old"] == V_OLD and result["version_new"] == V_NEW
    assert result["requirements"] == [] and result["requirement_gaps"] == []
    assert result["requirement_assessment"] == []


def test_ac_svc_02_invented_quote_is_rejected():
    updates = [_update("§ 4.1", "4.1", "Ausgedachtes Zitat", "Neu")]
    result = service.analyze_document(_doc(), V_OLD, V_NEW, analyze_fn=_fake(updates))
    (p,) = result["proposals"]
    assert p.valid is False
    assert "nicht wortwoertlich" in p.note


def test_ac_svc_02_requirements_block_passed_to_analysis_only_with_requirements():
    reqs = [Requirement(id="VG-01", title="Vorgabe", text="Synthetische Vorgabe", source="Quelle.docx")]
    calls = []
    with_req = service.analyze_document(_doc(), V_OLD, V_NEW, requirements=reqs,
                                        requirement_sources=["Quelle.docx"], analyze_fn=_fake([], calls))
    service.analyze_document(_doc(), V_OLD, V_NEW, analyze_fn=_fake([], calls))
    assert calls[0]["requirements_block"] and "VG-01" in calls[0]["requirements_block"]
    assert calls[1]["requirements_block"] is None
    assert with_req["requirement_gaps"] == [{"thema": "Lücke"}]
    assert with_req["requirement_assessment"] == [{"id": "VG-01"}]
    assert with_req["requirements"] == reqs


def test_ac_svc_02_requirement_sources_none_treated_as_empty(isolated_llm_log):
    reqs = [Requirement(id="VG-01", title="Vorgabe", text="Synthetische Vorgabe", source="Quelle.docx")]
    result = service.analyze_document(_doc(), V_OLD, V_NEW, requirements=reqs,
                                      requirement_sources=None, analyze_fn=_fake([]))
    assert result["requirement_sources"] == []
    runs = [r for r in _log_records(isolated_llm_log) if r.get("run_name") == "GoÄ-Analyse"]
    assert runs and runs[0]["run_context"]["requirements"] == "keine"


def test_ac_svc_02_split_proposals_sorts_valid_by_clause_and_keeps_rejected():
    updates = [
        _update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", "Neu A"),
        _update("§ 9", "9", "Nicht vorhanden", "Neu B"),
        _update("§ 2.1", "2.1", "Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.", "Neu C"),
    ]
    result = service.analyze_document(_doc(), V_OLD, V_NEW, analyze_fn=_fake(updates))
    valid, rejected = service.split_proposals(result)
    assert [p.clause_reference for p in valid] == ["§ 2.1", "§ 4.1"]
    assert [p.clause_reference for p in rejected] == ["§ 9"]


def test_ac_svc_02_validation_logged_as_before_and_api_key_not_logged(isolated_llm_log):
    updates = [_update("§ 4.1", "4.1", "Leistungen werden nach Ziffer 1 erstattet.", "Neu")]
    calls = []
    service.analyze_document(_doc(), V_OLD, V_NEW, api_key=FAKE_KEY, analyze_fn=_fake(updates, calls))
    assert calls[0]["api_key"] == FAKE_KEY
    records = _log_records(isolated_llm_log)
    events = [r for r in records if r.get("event") == "validation"]
    assert len(events) == 1
    ev = events[0]
    assert ev["run_name"] == "GoÄ-Analyse"
    assert ev["component"] == "GoÄ Validierung (deterministisch)"
    assert ev["run_context"] == {"document": "Test_AVB.docx", "version_old": V_OLD,
                                 "version_new": V_NEW, "requirements": "keine"}
    (prop,) = ev["data"]["proposals"]
    assert set(prop) == {"clause", "section", "valid", "found_in_document", "is_noop", "note"}
    assert prop["valid"] is True
    assert FAKE_KEY not in isolated_llm_log.LOG_FILE.read_text(encoding="utf-8")


def test_ac_svc_02_default_analysis_function_is_resolved_at_call_time(monkeypatch):
    """Ohne analyze_fn greift die Sperre auf goae.service.analyze_avb_agentic (kein Modellzugang)."""
    with pytest.raises(AssertionError, match="Echter Modell"):
        service.analyze_document(_doc(), V_OLD, V_NEW)


# --- AC-SVC-03: Pruefungen ---------------------------------------------------------------

CHECK_TEXT = (
    "§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
    "§ 4.1 Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.\n"
    "§ 9 Sonstiges."
)


@pytest.fixture
def versions(make_db):
    make_db(V_OLD, [("1", "Beratung", 5.0, "K"), ("2", "Untersuchung", 5.0, "K")])
    make_db(V_NEW, [("1", "Beratung", 5.0, "K"), ("2", "Untersuchung", 5.0, "K")])


def _reqs():
    return [Requirement(id=i, title=f"Vorgabe {i}", text="Synthetisch", source="Quelle.docx")
            for i in ("VG-01", "VG-02", "VG-03")]


def _check_result(updates, requirements=None, assessment=None):
    return {"name": "Test_AVB.docx", "text": CHECK_TEXT, "updates": updates,
            "requirements": requirements or [], "requirement_assessment": assessment or []}


def test_ac_svc_03_coverage_reports_mentioned_but_unaddressed_codes(versions):
    updates = [_update("§ 4.1", "4.1", "Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.", "Neu")]
    result = _check_result(updates)
    checks = service.check_document(result, V_OLD, V_NEW)
    assert checks.coverage.mentioned_codes == {"1", "2"}
    assert checks.coverage.missed_codes == {"2"}
    assert isinstance(checks, service.DocumentChecks)


def test_ac_svc_03_requirement_check_reports_used_and_conflicting(versions):
    updates = [_update("§ 4.1", "4.1", "Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.", "Neu",
                       applied_requirements=["VG-01"])]
    assessment = [{"requirement_id": "VG-01", "status": "angewendet", "comment": ""},
                  {"requirement_id": "VG-02", "status": "widerspruch_zur_neuen_goae", "comment": "Konflikt"}]
    checks = service.check_document(_check_result(updates, _reqs(), assessment), V_OLD, V_NEW)
    by_id = {c.requirement.id: c for c in checks.requirements["checks"]}
    assert by_id["VG-01"].used_in == ["§ 4.1"]
    assert by_id["VG-02"].status == "widerspruch_zur_neuen_goae"
    assert by_id["VG-02"].comment == "Konflikt"
    assert not by_id["VG-02"].used_in


def test_ac_svc_03_requirement_check_counts_only_valid_proposals_in_clause_order(versions):
    updates = [
        _update("§ 4.1", "4.1", "Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.", "Neu A",
                applied_requirements=["VG-01"]),
        _update("§ 9", "9", "Ausgedachtes Zitat", "Neu B", applied_requirements=["VG-03"]),
        _update("§ 2.1", "2.1", "Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.", "Neu C",
                applied_requirements=["VG-01"]),
    ]
    checks = service.check_document(_check_result(updates, _reqs()), V_OLD, V_NEW)
    by_id = {c.requirement.id: c for c in checks.requirements["checks"]}
    assert by_id["VG-01"].used_in == ["§ 2.1", "§ 4.1"]
    assert by_id["VG-03"].used_in == []
    assert by_id["VG-03"].status == "nicht_bewertet"
    # Abdeckung zaehlt wie bisher die rohen Updates (auch verworfene)
    assert checks.coverage.addressed_codes == {"1"}


def test_ac_svc_03_no_requirement_check_without_requirements(versions):
    updates = [_update("§ 4.1", "4.1", "Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.", "Neu")]
    checks = service.check_document(_check_result(updates), V_OLD, V_NEW)
    assert checks.requirements is None
    assert checks.coverage is not None


def test_ac_svc_03_versions_are_required_parameters(versions):
    with pytest.raises(TypeError):
        service.check_document(_check_result([]))
