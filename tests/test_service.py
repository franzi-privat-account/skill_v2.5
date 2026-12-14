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


# --- AC-SVC-04: Export ---

EXPORT_TEXT = (
    "§ 2.1 Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung.\n"
    "§ 4.1 Leistungen werden nach Ziffer 1 erstattet."
)
NEW_21 = "Die Erstattung erfolgt nach der GoÄ 2026 mit Faktor Alpha."
NEW_41 = "Leistungen werden nach Ziffer 1 in neuer Fassung Beta erstattet."
ORIG_21 = "Die Erstattung erfolgt nach GoÄ in der bisherigen Fassung."
ORIG_41 = "Leistungen werden nach Ziffer 1 erstattet."


def _export_result(requirements=None, gaps=None):
    updates = [
        _update("§ 2.1", "2.1", ORIG_21, NEW_21, applied_requirements=["VG-01"]),
        _update("§ 4.1", "4.1", ORIG_41, NEW_41),
    ]
    return {
        "name": "Export_AVB.docx", "text": EXPORT_TEXT, "updates": updates,
        "raw_bytes": _docx_bytes(EXPORT_TEXT.split("\n")),
        "requirements": requirements or [], "requirement_sources": ["Quelle.docx"] if requirements else [],
        "requirement_gaps": gaps or [], "requirement_assessment": [],
        "version_old": V_OLD, "version_new": V_NEW, "model": "test-modell",
    }


def _valid(result):
    valid, _ = service.split_proposals(result)
    assert len(valid) == 2
    return valid


def _all_text(data: bytes) -> str:
    """Alle Textknoten des Body (w:t und w:delText) plus Tabellen, in Dokumentreihenfolge."""
    d = docx.Document(io.BytesIO(data))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join(n.text or "" for n in d.element.body.iter() if n.tag in (ns + "t", ns + "delText"))


def _xml(data: bytes) -> str:
    return docx.Document(io.BytesIO(data)).element.xml


def test_ac_svc_04_export_creates_three_word_files_and_protocol():
    result = _export_result()
    valid = _valid(result)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    assert files.protocol_error is None
    tracked, clean, marked = (_all_text(b) for b in (files.tracked, files.clean, files.marked))
    for text in (tracked, clean, marked):
        assert NEW_21 in text and NEW_41 in text
    assert "<w:ins " in _xml(files.tracked) and "<w:del " in _xml(files.tracked)
    assert ORIG_21 not in clean and ORIG_41 not in clean
    assert files.protocol is not None
    docx.Document(io.BytesIO(files.protocol))


def test_ac_svc_04_only_selected_proposals_are_exported():
    result = _export_result()
    valid = _valid(result)
    chosen = [valid[0]]
    files = service.export_document(result, chosen, [chosen[0].proposed_text], None)
    for data in (files.tracked, files.clean, files.marked, files.protocol):
        text = _all_text(data)
        assert NEW_21 in text
        assert NEW_41 not in text


def test_ac_svc_04_protocol_contains_clause_reference_and_edited_text():
    result = _export_result()
    valid = _valid(result)
    from dataclasses import replace
    edited = replace(valid[0], proposed_text="Von der Fachabteilung angepasste Formulierung Gamma.")
    files = service.export_document(result, [edited], [valid[0].proposed_text], None)
    text = _all_text(files.protocol)
    assert "§ 2.1" in text
    assert "Von der Fachabteilung angepasste Formulierung Gamma." in text
    assert NEW_21 in text  # urspruenglicher KI-Vorschlag
    assert "Von der Fachabteilung angepasste Formulierung Gamma." in _all_text(files.clean)


def test_ac_svc_04_protocol_lists_active_requirements_and_gaps(versions):
    reqs = _reqs()[:2]
    result = _export_result(requirements=reqs, gaps=[{"gap_topic": "Lückenthema Delta"}])
    valid = _valid(result)
    checks = service.check_document(result, V_OLD, V_NEW)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], checks.requirements)
    text = _all_text(files.protocol)
    assert "Abdeckung der Kundenvorgaben" in text
    assert "VG-01" in text and "VG-02" in text
    assert "Angewendet in" in text
    assert "Lückenthema Delta" in text


def test_ac_svc_04_protocol_failure_keeps_three_word_files(monkeypatch):
    result = _export_result()
    valid = _valid(result)

    def _fail(*args, **kwargs):
        raise RuntimeError("Protokoll kaputt")

    monkeypatch.setattr(service, "build_change_protocol_docx", _fail)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    assert files.protocol is None
    assert "Protokoll kaputt" in files.protocol_error
    for data in (files.tracked, files.clean, files.marked):
        assert NEW_21 in _all_text(data)
