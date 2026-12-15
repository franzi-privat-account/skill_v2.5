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


class _Sentinel(Exception):
    """Eigene Ausnahme: beweist, dass genau die Ersatzfunktion aufgerufen wurde."""


def _raise_sentinel(*args, **kwargs):
    raise _Sentinel("default-analysis")


def test_ac_svc_02_default_analysis_function_is_resolved_at_call_time(monkeypatch):
    """Ohne analyze_fn wird `goae.service.analyze_avb_agentic` zur Aufrufzeit aufgeloest."""
    monkeypatch.setattr(service, "analyze_avb_agentic", _raise_sentinel)
    with pytest.raises(_Sentinel):
        service.analyze_document(_doc(), V_OLD, V_NEW)


def test_ac_svc_02_profiler_callback_is_passed_through():
    cb = lambda codes, concepts: None  # noqa: E731
    calls = []
    service.analyze_document(_doc(), V_OLD, V_NEW, on_profiler_done=cb, analyze_fn=_fake([], calls))
    assert calls[0]["on_profiler_done"] is cb


def test_ac_svc_02_run_context_lists_requirement_sources(isolated_llm_log):
    reqs = [Requirement(id="VG-01", title="Vorgabe", text="Synthetisch", source="Quelle.docx")]
    service.analyze_document(_doc(), V_OLD, V_NEW, requirements=reqs,
                             requirement_sources=["Quelle.docx"], analyze_fn=_fake([]))
    runs = [r for r in _log_records(isolated_llm_log) if r.get("run_name") == "GoÄ-Analyse"]
    assert runs and runs[0]["run_context"]["requirements"] == "Quelle.docx"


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


def test_ac_svc_03_rejected_proposal_still_counts_as_addressed_code(versions):
    updates = [
        _update("§ 4.1", "4.1", "Leistungen nach Ziffer 1 und Ziffer 2 werden erstattet.", "Neu A"),
        _update("§ 9", "9", "Ausgedachtes Zitat", "Neu B", related_goae_codes=["2"]),
    ]
    result = _check_result(updates)
    _, rejected = service.split_proposals(result)
    assert [p.clause_reference for p in rejected] == ["§ 9"]
    checks = service.check_document(result, V_OLD, V_NEW)
    assert checks.coverage.addressed_codes == {"1", "2"}
    assert checks.coverage.missed_codes == set()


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


def _all_parts_xml(data: bytes) -> str:
    """XML aller Teile des Pakets (Body, Kommentare), damit commentReference und comments gefunden werden."""
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "".join(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".xml"))


def test_ac_svc_04_marked_version_differs_from_clean_and_tracked():
    result = _export_result()
    valid = _valid(result)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    marked, clean, tracked = (_xml(b) for b in (files.marked, files.clean, files.tracked))
    assert "<w:highlight " in marked and "commentReference" in marked
    assert "<w:highlight " not in clean and "commentReference" not in clean
    assert "<w:ins " not in marked and "<w:del " not in marked
    assert "<w:ins " not in clean and "<w:del " not in clean
    assert "<w:ins " in tracked and "<w:del " in tracked
    assert "<w:highlight " not in tracked
    assert files.marked != files.clean != files.tracked
    # Begruendung als Word-Kommentar nur in der markierten Fassung
    assert "synthetisch" in _all_parts_xml(files.marked)
    assert "synthetisch" not in _all_parts_xml(files.clean)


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


def test_ac_svc_04_protocol_contains_versions_model_and_source(versions):
    result = _export_result(requirements=_reqs()[:1])
    valid = _valid(result)
    checks = service.check_document(result, V_OLD, V_NEW)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], checks.requirements)
    text = _all_text(files.protocol)
    for part in (V_OLD, V_NEW, "test-modell", "Quelle.docx"):
        assert part in text, part


def test_ac_svc_04_gaps_without_requirement_check_are_not_in_protocol():
    result = _export_result(gaps=[{"gap_topic": "Lückenthema Delta"}])
    valid = _valid(result)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    assert "Lückenthema Delta" not in _all_text(files.protocol)
    assert "Abdeckung der Kundenvorgaben" not in _all_text(files.protocol)


def test_ac_svc_04_warnings_report_quote_missing_in_docx():
    from dataclasses import replace
    result = _export_result()
    valid = _valid(result)
    unplaceable = replace(valid[0], original_excerpt="Dieser Satz steht nicht im Word-Dokument.")
    files = service.export_document(result, [unplaceable], [unplaceable.proposed_text], None)
    assert files.warnings
    assert any("§ 2.1" in w for w in files.warnings)
    assert files.warnings == sorted(set(files.warnings))
    clean_ok = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    assert clean_ok.warnings == []


def test_ac_svc_04_protocol_failure_without_message_reports_exception_name(monkeypatch):
    result = _export_result()
    valid = _valid(result)

    def _silent(*args, **kwargs):
        raise ValueError()

    monkeypatch.setattr(service, "build_change_protocol_docx", _silent)
    files = service.export_document(result, valid, [u.proposed_text for u in valid], None)
    assert files.protocol is None
    assert files.protocol_error == "ValueError"


@pytest.mark.parametrize("missing", ["version_old", "version_new"])
def test_ac_svc_04_missing_version_in_result_is_a_programming_error(missing):
    result = _export_result()
    valid = _valid(result)
    del result[missing]
    with pytest.raises(KeyError):
        service.export_document(result, valid, [u.proposed_text for u in valid], None)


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


# --- AC-SVC-01: Lauf ohne Streamlit (eigener Subprozess) -----------------------------------
# Hinweis (A17): Dieser Test ersetzt den Feature-Test mit einem Beispiel-AVB nicht. Er arbeitet nur
# mit einem synthetischen .docx und ohne echten Modellzugang.

_NO_STREAMLIT_SCRIPT = r'''
import sys
sys.modules["streamlit"] = None
import dotenv
dotenv.load_dotenv = lambda *a, **k: False  # keine echte .env laden (goae.config ruft das beim Import)

import io, os, pathlib
import docx

tmp = pathlib.Path(sys.argv[1])
mode = sys.argv[2]

if mode == "probe":
    try:
        import goae.ui.llm_log_view  # importiert streamlit
    except ModuleNotFoundError as e:
        print("PROBE_MODULE_NOT_FOUND", e.name)
        sys.exit(0)
    print("PROBE_IMPORTED")
    sys.exit(3)

from goae.core import db, llm_logger
db.DB_PATH = tmp / "svc.db"
llm_logger.LOG_DIR = tmp / "logs"
llm_logger.LOG_FILE = tmp / "logs" / "llm_calls.jsonl"

import anthropic
from goae import service


def boom(*a, **k):
    raise AssertionError("Echter Modell- oder Client-Aufruf")


anthropic.Anthropic = boom
service.analyze_avb_agentic = boom

conn = db.get_connection()
for version in ("OLD", "NEW"):
    for code, text in (("1", "Beratung"), ("2", "Untersuchung")):
        conn.execute(
            "INSERT INTO goae_chunks(version, code, chapter, raw_text, fee_value, fee_currency) "
            "VALUES (?, ?, ?, ?, ?, ?)", (version, code, "K", text, 5.0, "EUR"))
        conn.execute("INSERT INTO goae_fts(version, code, raw_text) VALUES (?, ?, ?)", (version, code, text))
conn.commit()
conn.close()

ORIG = "Die Erstattung erfolgt nach Ziffer 1 und Ziffer 2 in der bisherigen Fassung."
NEW = "Die Erstattung erfolgt nach der neuen GoÄ mit Faktor Alpha."
paragraphs = ["§ 2.1 " + ORIG, "§ 9 Sonstiges."]
d = docx.Document()
for p in paragraphs:
    d.add_paragraph(p)
buf = io.BytesIO()
d.save(buf)

def all_text(data):
    body = docx.Document(io.BytesIO(data)).element.body
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "".join(n.text or "" for n in body.iter() if n.tag in (ns + "t", ns + "delText"))

def upd(clause, section, original, proposed):
    return {"clause_reference": clause, "document_section": section, "original_excerpt": original,
            "proposed_text": proposed, "reasoning": "synthetisch", "related_goae_codes": ["1"],
            "related_general_provisions": []}

seen_keys = []

def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
    seen_keys.append(api_key)
    return {"updates": [upd("§ 2.1", "2.1", ORIG, NEW), upd("§ 9", "9", "Ausgedachtes Zitat", "Neu")],
            "usage": {}}

key = os.environ["ANTHROPIC_API_KEY"]
doc = service.read_document("Synthetisch.docx", buf.getvalue())
assert "§ 2.1 " + ORIG in doc["text"], doc["text"]
result = service.analyze_document(doc, "OLD", "NEW", api_key=key, analyze_fn=fake)
assert seen_keys == [key]
valid, rejected = service.split_proposals(result)
assert [p.clause_reference for p in valid] == ["§ 2.1"], valid
assert [p.clause_reference for p in rejected] == ["§ 9"], rejected
checks = service.check_document(result, "OLD", "NEW")
assert checks.coverage.missed_codes == {"2"}, checks.coverage.missed_codes
assert checks.requirements is None
files = service.export_document(result, valid, [u.proposed_text for u in valid], checks.requirements)
assert files.protocol_error is None, files.protocol_error
for data in (files.tracked, files.clean, files.marked, files.protocol):
    assert data and len(data) > 0
    assert NEW in all_text(data), "neue Formulierung fehlt"
assert ORIG not in all_text(files.clean)
log_text = llm_logger.LOG_FILE.read_text(encoding="utf-8")
assert key not in log_text and "validation" in log_text

assert sys.modules.get("streamlit") is None
assert not [m for m in sys.modules if m.startswith("streamlit.")]
print("OK")
'''


def _run_no_streamlit(tmp_path, mode):
    import os
    import subprocess
    import sys
    from pathlib import Path

    script = tmp_path / "run_without_streamlit.py"
    script.write_text(_NO_STREAMLIT_SCRIPT, encoding="utf-8")
    src = str(Path(__file__).resolve().parents[1] / "src")
    env = os.environ.copy()
    env["ANTHROPIC_API_KEY"] = "sk-" + "ant-" + "y" * 30  # Fake, zur Laufzeit gebaut
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.pathsep.join(p for p in (src, env.get("PYTHONPATH")) if p)
    return subprocess.run(
        [sys.executable, str(script), str(tmp_path), mode], cwd=tmp_path, env=env,
        capture_output=True, encoding="utf-8", errors="replace", timeout=120,
    )


def test_ac_svc_01_service_runs_analysis_check_export_without_streamlit(tmp_path):
    proc = _run_no_streamlit(tmp_path, "run")
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr[-2000:]}"
    assert proc.stdout.strip().endswith("OK")


def test_ac_svc_01_counter_probe_ui_module_needs_streamlit(tmp_path):
    """Gegenprobe: Mit gesperrtem streamlit scheitert der Import eines UI-Moduls."""
    proc = _run_no_streamlit(tmp_path, "probe")
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr[-2000:]}"
    assert "PROBE_MODULE_NOT_FOUND streamlit" in proc.stdout


def test_ac_svc_01_service_module_does_not_import_streamlit_statically():
    import ast
    from pathlib import Path

    src = Path(service.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                "import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant):
            imported.add(str(node.args[0].value))
    assert not [m for m in imported if m == "streamlit" or m.startswith("streamlit.")], imported
    assert not [m for m in imported if m.startswith("goae.ui")], imported


# --- AC-SVC-06: Golden-Test-Set -----------------------------------------------------------

def _golden_fake(updates, usage=None, seen=None):
    def fake(avb_text, version_old, version_new, api_key=None):
        if seen is not None:
            seen.append({"text": avb_text, "api_key": api_key, "versions": (version_old, version_new)})
        return {"updates": updates, "usage": usage if usage is not None else {}}
    return fake


def _golden_case(name="Fall_A.docx", **extra):
    return {"document": name, "file_path": name, "note": "synthetisch", **extra}


def _write_docx(root, name, text=CHECK_TEXT):
    (root / name).write_bytes(_docx_bytes((text,)))


def test_ac_svc_06_golden_case_passes_and_summary_sums_cost_and_duration(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    _write_docx(tmp_path, "Fall_B.docx")
    golden = {"cases": [_golden_case("Fall_A.docx", expected_min_updates=1),
                        _golden_case("Fall_B.docx", expected_min_updates=1)]}
    usages = iter([{"estimated_cost_usd": 0.25, "elapsed_seconds": 2.0},
                   {"estimated_cost_usd": 0.5, "elapsed_seconds": 3.5}])
    seen = []

    def fake(avb_text, version_old, version_new, api_key=None):
        seen.append((version_old, version_new, api_key))
        return {"updates": [_update("§ 4.1", "4.1", "x", "y")], "usage": next(usages)}

    out = service.run_golden_test_set(golden, V_OLD, V_NEW, api_key=FAKE_KEY, analyze_fn=fake, root=tmp_path)
    assert [r["passed"] for r in out["results"]] == [True, True]
    assert [r["reasons"] for r in out["results"]] == [[], []]
    assert [r["n_updates"] for r in out["results"]] == [1, 1]
    assert out["results"][0]["case"] is golden["cases"][0]
    assert out["not_loadable"] == []
    assert out["summary"] == {"passed": 2, "evaluated": 2, "not_loadable": 0,
                              "total_cost_usd": pytest.approx(0.75), "total_seconds": pytest.approx(5.5)}
    assert seen == [(V_OLD, V_NEW, FAKE_KEY)] * 2


@pytest.mark.parametrize("case_extra, updates, reason_part", [
    ({"expected_min_updates": 2}, [_update("§ 4.1", "4.1", "x", "y")], "erwartet mind. 2 Vorschläge, bekam 1"),
    ({"expected_max_updates": 0}, [_update("§ 4.1", "4.1", "x", "y")], "erwartet max. 0 Vorschläge, bekam 1"),
    ({"expected_flagged_topics_any_of": ["Thema X"]},
     [_update("§ 4.1", "4.1", "x", "y", related_general_provisions=["Anderes Thema"])],
     "keines der erwarteten Themen wurde referenziert"),
    ({}, [_update("§ 4.1", "4.1", "x", "y", related_goae_codes=["9999"])], "1 Faktenwidersprüche"),
])
def test_ac_svc_06_golden_case_fails_with_reasons(tmp_path, versions, case_extra, updates, reason_part):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(**case_extra)]}
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake(updates), root=tmp_path)
    (r,) = out["results"]
    assert r["passed"] is False
    assert r["reasons"] == [reason_part]
    assert out["summary"]["passed"] == 0 and out["summary"]["evaluated"] == 1


def test_ac_svc_06_golden_topic_hit_passes(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(expected_flagged_topics_any_of=["Thema X", "Thema Y"])]}
    updates = [_update("§ 4.1", "4.1", "x", "y", related_general_provisions=["Thema Y"])]
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake(updates), root=tmp_path)
    assert out["results"][0]["passed"] is True and out["results"][0]["reasons"] == []


def test_ac_svc_06_golden_count_equal_to_max_passes(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(expected_min_updates=1, expected_max_updates=1)]}
    updates = [_update("§ 4.1", "4.1", "x", "y")]
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake(updates), root=tmp_path)
    assert out["results"][0]["passed"] is True


def test_ac_svc_06_golden_summary_sums_over_passed_and_failed_cases(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    _write_docx(tmp_path, "Fall_B.docx")
    golden = {"cases": [_golden_case("Fall_A.docx"), _golden_case("Fall_B.docx", expected_min_updates=5)]}
    usages = iter([{"estimated_cost_usd": 0.25, "elapsed_seconds": 2.0},
                   {"estimated_cost_usd": 0.5, "elapsed_seconds": 3.5}])

    def fake(avb_text, version_old, version_new, api_key=None):
        return {"updates": [], "usage": next(usages)}

    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=fake, root=tmp_path)
    assert [r["passed"] for r in out["results"]] == [True, False]
    assert out["summary"] == {"passed": 1, "evaluated": 2, "not_loadable": 0,
                              "total_cost_usd": pytest.approx(0.75), "total_seconds": pytest.approx(5.5)}


def test_ac_svc_06_golden_case_with_two_reasons_lists_both_in_order(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(expected_min_updates=2, expected_flagged_topics_any_of=["Thema X"])]}
    updates = [_update("§ 4.1", "4.1", "x", "y", related_goae_codes=["9999"])]
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake(updates), root=tmp_path)
    (r,) = out["results"]
    assert r["passed"] is False
    assert r["reasons"] == ["erwartet mind. 2 Vorschläge, bekam 1",
                            "keines der erwarteten Themen wurde referenziert",
                            "1 Faktenwidersprüche"]


def test_ac_svc_06_golden_expected_codes_mentioned_is_not_a_criterion(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(expected_codes_mentioned=["77"])]}
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake([]), root=tmp_path)
    assert out["results"][0]["passed"] is True


def test_ac_svc_06_golden_counts_raw_proposals_not_validated(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    golden = {"cases": [_golden_case(expected_min_updates=1)]}
    invented = [_update("§ 4.1", "4.1", "Dieses Zitat steht nirgends.", "Neu")]
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake(invented), root=tmp_path)
    assert out["results"][0]["n_updates"] == 1 and out["results"][0]["passed"] is True


def test_ac_svc_06_missing_reference_document_reported_via_callback_and_other_cases_run(tmp_path, versions):
    _write_docx(tmp_path, "Fall_B.docx")
    golden = {"cases": [_golden_case("Fehlt.docx"), _golden_case("Fall_B.docx")]}
    reported = []
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake([]), root=tmp_path,
                                      on_not_loadable=lambda case, error: reported.append((case, error)))
    assert len(reported) == 1
    assert reported[0][0] is golden["cases"][0]
    assert isinstance(reported[0][1], str) and reported[0][1]
    assert out["not_loadable"] == [{"case": golden["cases"][0], "error": reported[0][1]}]
    assert [r["case"]["document"] for r in out["results"]] == ["Fall_B.docx"]
    assert out["summary"]["not_loadable"] == 1 and out["summary"]["evaluated"] == 1


def test_ac_svc_06_missing_reference_document_without_callback_does_not_fail(tmp_path, versions):
    golden = {"cases": [_golden_case("Fehlt.docx")]}
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake([]), root=tmp_path)
    assert out["results"] == [] and len(out["not_loadable"]) == 1


def test_ac_svc_06_analysis_error_aborts_run(tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")

    def failing(*args, **kwargs):
        raise RuntimeError("Modellfehler")

    with pytest.raises(RuntimeError, match="Modellfehler"):
        service.run_golden_test_set({"cases": [_golden_case()]}, V_OLD, V_NEW, analyze_fn=failing,
                                    root=tmp_path)


def test_ac_svc_06_default_analysis_function_is_resolved_at_call_time(monkeypatch, tmp_path, versions):
    _write_docx(tmp_path, "Fall_A.docx")
    monkeypatch.setattr(service, "analyze_avb_agentic", _raise_sentinel)
    with pytest.raises(_Sentinel):
        service.run_golden_test_set({"cases": [_golden_case()]}, V_OLD, V_NEW, root=tmp_path)


def _pdf_bytes(text):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    })
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("ascii"))
    page.replace_contents(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_ac_svc_06_pdf_reference_document_is_loaded(tmp_path, versions):
    (tmp_path / "Fall_P.pdf").write_bytes(_pdf_bytes("Synthetic reference text"))
    golden = {"cases": [_golden_case("Fall_P.pdf")]}
    seen = []
    out = service.run_golden_test_set(golden, V_OLD, V_NEW, analyze_fn=_golden_fake([], seen=seen),
                                      root=tmp_path)
    assert out["not_loadable"] == []
    assert len(out["results"]) == 1
    assert "Synthetic reference text" in seen[0]["text"]


# --- Runde 2 (Fix 2): Sortierung, Ergebnisfelder, Versionsreihenfolge im Golden-Lauf -------------

SORT_TEXT = (
    "Zehn Zehnter Absatz.\nNeun Neunter Absatz.\nZwei-zehn Absatz.\nZwei-neun Absatz.\n"
    "Ohne Nummer Absatz.\nNull-fuenf Absatz."
)


def _sort_result(updates):
    return {"name": "Sort_AVB.docx", "text": SORT_TEXT, "updates": updates}


def test_ac_svc_02_split_proposals_sorts_numerically_not_as_strings():
    updates = [
        _update("§ 10", "10", "Zehn Zehnter Absatz.", "A"),
        _update("§ 2.10", "2.10", "Zwei-zehn Absatz.", "B"),
        _update("§ 9", "9", "Neun Neunter Absatz.", "C"),
        _update("§ 2.9", "2.9", "Zwei-neun Absatz.", "D"),
    ]
    valid, rejected = service.split_proposals(_sort_result(updates))
    assert rejected == []
    assert [p.clause_reference for p in valid] == ["§ 2.9", "§ 2.10", "§ 9", "§ 10"]


def test_ac_svc_02_split_proposals_falls_back_to_clause_reference_without_section():
    updates = [
        _update("§ 1.2", "1.2", "Zehn Zehnter Absatz.", "A"),
        _update("§ 0.5", "", "Null-fuenf Absatz.", "B"),
        _update("Anhang", "", "Ohne Nummer Absatz.", "C"),
    ]
    valid, _ = service.split_proposals(_sort_result(updates))
    # ohne Fallback stuende "§ 0.5" hinter "§ 1.2"; ohne jede Nummer kommt die Klausel zuletzt
    assert [p.clause_reference for p in valid] == ["§ 0.5", "§ 1.2", "Anhang"]


def test_ac_svc_02_result_carries_current_model_and_empty_usage_without_usage_in_response(isolated_llm_log):
    other = next(m for m in isolated_llm_log.MODELS if m != isolated_llm_log.DEFAULT_MODEL)
    isolated_llm_log.set_model(other)

    def fake(avb_text, version_old, version_new, api_key=None, on_profiler_done=None, requirements_block=None):
        return {"updates": []}

    result = service.analyze_document(_doc(), V_OLD, V_NEW, analyze_fn=fake)
    assert result["model"] == other != isolated_llm_log.DEFAULT_MODEL
    assert result["usage"] == {}


def test_ac_svc_06_golden_check_coverage_gets_old_version_first(tmp_path, make_db):
    """Ziffer 3 gibt es nur in der alten Version. "unveraendert" gegen eine gestrichene Ziffer ist ein
    Faktenwiderspruch, aber nur bei richtiger Versionsreihenfolge."""
    make_db(V_OLD, [("1", "Beratung", 5.0, "K"), ("3", "Besuch", 5.0, "K")])
    make_db(V_NEW, [("1", "Beratung", 5.0, "K")])
    _write_docx(tmp_path, "Fall_A.docx")
    updates = [_update("§ 4.1", "4.1", "x", "y", related_goae_codes=["3"], reasoning="Ziffer 3 ist unverändert.")]
    out = service.run_golden_test_set({"cases": [_golden_case()]}, V_OLD, V_NEW,
                                      analyze_fn=_golden_fake(updates), root=tmp_path)
    (r,) = out["results"]
    assert r["passed"] is False
    assert r["reasons"] == ["1 Faktenwidersprüche"]
    assert "gestrichen" in r["coverage"].factual_errors[0]
