import io
import json
from types import SimpleNamespace

import pytest

from goae.avb import avb_updater as up

AVB = "Die Erstattung erfolgt im Rahmen der Höchstsätze der GOÄ. Weitere Regelungen folgen."
ORIGINAL = "im Rahmen der Höchstsätze der GOÄ"
PROPOSED = "nach der jeweils geltenden Fassung der GOÄ"


def raw(**overrides):
    base = {"clause_reference": "§ 1", "original_excerpt": ORIGINAL, "proposed_text": PROPOSED,
            "reasoning": "Höchstsatz entfällt", "related_goae_codes": ["1"]}
    base.update(overrides)
    return base


# --- validate_avb_updates --------------------------------------------------------------------

def test_valid_update_is_found_changed_and_valid():
    (u,) = up.validate_avb_updates(AVB, [raw()])
    assert u.found_in_document and not u.is_noop and u.valid and u.note == ""


def test_quote_not_in_document_is_invalid():
    (u,) = up.validate_avb_updates(AVB, [raw(original_excerpt="Dieser Satz steht nirgends")])
    assert not u.found_in_document and not u.valid
    assert "nicht wortwoertlich" in u.note


def test_empty_original_counts_as_not_found():
    (u,) = up.validate_avb_updates(AVB, [raw(original_excerpt="")])
    assert not u.found_in_document and not u.valid


@pytest.mark.parametrize("proposed", [ORIGINAL, ORIGINAL + "  ", "  " + ORIGINAL])
def test_identical_proposal_is_noop(proposed):
    (u,) = up.validate_avb_updates(AVB, [raw(proposed_text=proposed)])
    assert u.is_noop and not u.valid and "identisch" in u.note


def test_empty_proposal_is_invalid():
    (u,) = up.validate_avb_updates(AVB, [raw(proposed_text="   ")])
    assert not u.valid and u.note == "Leerer Vorschlag."


def test_validation_normalises_optional_fields():
    (u,) = up.validate_avb_updates(AVB, [raw(applied_requirements=[" VG-01 ", 2], document_section=3)])
    assert u.applied_requirements == ["VG-01", "2"]
    assert u.document_section == "3"
    assert u.related_general_provisions == [] and u.requirement_note == ""


def test_validation_preserves_order_and_count():
    updates = up.validate_avb_updates(
        AVB, [raw(clause_reference="a"), raw(clause_reference="b", original_excerpt="nope"), raw(clause_reference="c")])
    assert [(u.clause_reference, u.valid) for u in updates] == [("a", True), ("b", False), ("c", True)]


# --- apply_updates ---------------------------------------------------------------------------

def test_apply_replaces_every_occurrence():
    text = f"{ORIGINAL}. Und nochmals {ORIGINAL}."
    (u,) = up.validate_avb_updates(text, [raw()])
    assert up.apply_updates(text, [u]) == f"{PROPOSED}. Und nochmals {PROPOSED}."


def test_apply_skips_invalid_updates():
    updates = up.validate_avb_updates(AVB, [raw(original_excerpt="nirgends"), raw(proposed_text=ORIGINAL)])
    assert up.apply_updates(AVB, updates) == AVB


def test_apply_without_updates_returns_text_unchanged():
    assert up.apply_updates(AVB, []) == AVB


# --- build_goae_reform_summary ---------------------------------------------------------------

def _comparison(changed, unchanged=0):
    return {"removed": ["3"], "added": ["4", "5"], "changed": changed, "unchanged_count": unchanged}


def _item(code, old, new, notable=False, shift=None):
    return {"code": code, "old_fee": old, "new_fee": new, "notable_shift": notable, "implied_factor_shift": shift}


def test_reform_summary_counts_and_fee_formatting():
    summary = up.build_goae_reform_summary(_comparison([_item("1", 5.0, None), _item("2", None, 3.0)], unchanged=7))
    assert "Gestrichene Ziffern (nur in der alten Fassung): 1" in summary
    assert "Neu eingefuehrte Ziffern (nur im Entwurf): 2" in summary
    assert "Geaenderte Ziffern (Text und/oder Gebuehr unterschiedlich): 2" in summary
    assert "Unveraendert gebliebene Ziffern: 7" in summary
    assert "Ziffer 1: 5.00€ -> n/a" in summary
    assert "Ziffer 2: n/a -> 3.00€" in summary
    assert "Hinweis: keine der gemeinsamen Ziffern" not in summary


def test_reform_summary_hint_when_every_common_code_changed():
    summary = up.build_goae_reform_summary(_comparison([_item("1", 5.0, 6.0)], unchanged=0))
    assert "Hinweis: keine der gemeinsamen Ziffern" in summary


def test_reform_summary_lists_notable_shifts():
    summary = up.build_goae_reform_summary(
        _comparison([_item("1", 10.0, 40.0, notable=True, shift=1.74), _item("2", 5.0, 11.5)], unchanged=1))
    assert "Auffaellige wirtschaftliche Verschiebungen (1 von 2" in summary
    assert "Ziffer 1: Faktor 1.74" in summary


def test_reform_summary_limits_examples():
    items = [_item(str(i), 1.0, 2.0) for i in range(1, 21)]
    summary = up.build_goae_reform_summary(_comparison(items, unchanged=1), max_examples=3)
    assert summary.count("  - Ziffer ") == 3


# --- Paragraphen-Referenzdatei ---------------------------------------------------------------

@pytest.fixture
def provisions_file(tmp_path):
    path = tmp_path / "provisions.json"
    path.write_text(json.dumps({"provisions": [{
        "topic": "Thema A", "old_reference": "§ 5 alt", "new_reference": "§ 4 neu",
        "old_rule": "alte Regel", "new_rule": "neue Regel", "relevance_for_avb": "wichtig"}]}), encoding="utf-8")
    return path


def test_general_provisions_summary_formats_each_provision(provisions_file):
    summary = up.build_general_provisions_summary(provisions_file)
    assert "- Thema A (§ 5 alt -> § 4 neu)" in summary
    assert "Alt: alte Regel" in summary and "Neu: neue Regel" in summary
    assert "Relevanz fuer AVB: wichtig" in summary


def test_general_provisions_summary_for_shipped_data_covers_every_topic():
    from goae.config import GENERAL_PROVISIONS_PATH

    data = json.loads(GENERAL_PROVISIONS_PATH.read_text(encoding="utf-8"))
    assert data["provisions"], "Referenzdatei darf nicht leer sein"
    summary = up.build_general_provisions_summary()
    for p in data["provisions"]:
        assert p["topic"] in summary
        assert {"old_reference", "new_reference", "old_rule", "new_rule", "relevance_for_avb"} <= set(p)


def test_get_provision_by_topic(fresh_provisions_cache, provisions_file):
    found = up.get_provision_by_topic("Thema A", provisions_file)
    assert found["new_reference"] == "§ 4 neu"
    assert up.get_provision_by_topic("Gibt es nicht", provisions_file) is None


def test_get_provision_by_topic_respects_path_argument(fresh_provisions_cache, provisions_file, tmp_path):
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"provisions": [{"topic": "Thema B", "old_reference": "x", "new_reference": "y"}]}),
                     encoding="utf-8")
    assert up.get_provision_by_topic("Thema A", provisions_file) is not None
    assert up.get_provision_by_topic("Thema B", other) is not None


def _write_provisions(path, *topics):
    path.write_text(json.dumps({"provisions": [
        {"topic": t, "old_reference": f"alt {t}", "new_reference": f"neu {t}"} for t in topics]}),
        encoding="utf-8")


def test_ac_prov_01_each_path_returns_its_own_provisions(fresh_provisions_cache, tmp_path):
    file_a = tmp_path / "a.json"
    file_b = tmp_path / "b.json"
    _write_provisions(file_a, "Thema A")
    _write_provisions(file_b, "Thema B")
    assert up.get_provision_by_topic("Thema A", file_a)["new_reference"] == "neu Thema A"
    assert up.get_provision_by_topic("Thema B", file_b)["new_reference"] == "neu Thema B"
    assert up.get_provision_by_topic("Thema A", file_b) is None
    assert up.get_provision_by_topic("Thema B", file_a) is None


def test_ac_prov_02_same_path_read_only_once(fresh_provisions_cache, tmp_path):
    file_a = tmp_path / "a.json"
    _write_provisions(file_a, "Thema A", "Thema B")
    first = up.get_provision_by_topic("Thema A", file_a)
    file_a.unlink()
    second = up.get_provision_by_topic("Thema B", file_a)  # wirft FileNotFoundError, wenn neu gelesen
    assert first["new_reference"] == "neu Thema A"
    assert second["new_reference"] == "neu Thema B"


def test_ac_prov_03_default_path_unchanged_after_other_path(fresh_provisions_cache, provisions_file):
    from goae.config import GENERAL_PROVISIONS_PATH

    shipped = json.loads(GENERAL_PROVISIONS_PATH.read_text(encoding="utf-8"))["provisions"][0]
    assert up.get_provision_by_topic("Thema A", provisions_file) is not None
    assert up.get_provision_by_topic(shipped["topic"]) == shipped
    assert up.get_provision_by_topic("Gibt es nicht") is None


def test_ac_prov_04_relative_and_absolute_path_share_cache(fresh_provisions_cache, tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.chdir(tmp_path)
    _write_provisions(tmp_path / "provisions.json", "Thema A", "Thema B")
    first = up.get_provision_by_topic("Thema A", Path("provisions.json"))
    (tmp_path / "provisions.json").unlink()
    assert up.get_provision_by_topic("Thema A", tmp_path / "provisions.json") == first
    assert up.get_provision_by_topic("Thema B", tmp_path / "provisions.json")["new_reference"] == "neu Thema B"
    assert len(up._GENERAL_PROVISIONS_CACHE) == 1


def test_ac_prov_05_same_filename_in_different_dirs_kept_apart(fresh_provisions_cache, tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    file_a = dir_a / "provisions.json"
    file_b = dir_b / "provisions.json"
    _write_provisions(file_a, "Thema A")
    _write_provisions(file_b, "Thema B")
    assert up.get_provision_by_topic("Thema A", file_a)["new_reference"] == "neu Thema A"
    assert up.get_provision_by_topic("Thema B", file_b)["new_reference"] == "neu Thema B"
    assert up.get_provision_by_topic("Thema B", file_a) is None
    assert up.get_provision_by_topic("Thema A", file_b) is None
    assert len(up._GENERAL_PROVISIONS_CACHE) == 2


def test_ac_prov_06_missing_file_not_cached_and_loaded_later(fresh_provisions_cache, tmp_path):
    path = tmp_path / "provisions.json"
    with pytest.raises(FileNotFoundError):
        up.get_provision_by_topic("Thema A", path)
    assert up._GENERAL_PROVISIONS_CACHE == {}
    _write_provisions(path, "Thema A")
    assert up.get_provision_by_topic("Thema A", path)["new_reference"] == "neu Thema A"
    assert len(up._GENERAL_PROVISIONS_CACHE) == 1


def test_ac_prov_07_symlink_and_target_share_one_cache_entry(fresh_provisions_cache, tmp_path):
    target = tmp_path / "provisions.json"
    link = tmp_path / "link.json"
    _write_provisions(target, "Thema A", "Thema B")
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symlinks hier nicht anlegbar (z. B. Windows ohne Rechte): {exc}")
    first = up.get_provision_by_topic("Thema A", target)
    _write_provisions(target, "Thema X")  # Ziel ueberschreiben: veralteter Inhalt beweist Cache-Treffer
    via_link = up.get_provision_by_topic("Thema A", link)
    assert first["new_reference"] == "neu Thema A"
    assert via_link == first
    assert len(up._GENERAL_PROVISIONS_CACHE) == 1


# --- Labels und Kommentare -------------------------------------------------------------------

def _update(**kw):
    base = dict(reasoning="Begruendung", related_goae_codes=[], related_general_provisions=[],
                applied_requirements=[], requirement_note="")
    base.update(kw)
    return SimpleNamespace(**base)


def test_basis_labels_for_codes_and_known_and_unknown_topics(fresh_provisions_cache):
    from goae.config import GENERAL_PROVISIONS_PATH

    known = json.loads(GENERAL_PROVISIONS_PATH.read_text(encoding="utf-8"))["provisions"][0]
    labels = up.goae_basis_labels(_update(related_goae_codes=["5", "250"],
                                          related_general_provisions=[known["topic"], "Unbekanntes Thema"]))
    assert labels[:2] == ["GOÄ-Ziffer 5", "GOÄ-Ziffer 250"]
    assert labels[2] == f"{known['topic']}: {known['old_reference']} → {known['new_reference']}"
    assert labels[3] == "Unbekanntes Thema"


def test_change_comment_contains_reasoning_basis_and_requirements(fresh_provisions_cache):
    comment = up.build_change_comment(_update(related_goae_codes=["1"], applied_requirements=["VG-01"],
                                              requirement_note="siehe Richtlinie"))
    assert comment.splitlines() == ["Begründung: Begruendung", "GoÄ-Bezug: GOÄ-Ziffer 1",
                                    "Vorgabe(n): VG-01 – siehe Richtlinie"]


def test_change_comment_minimal(fresh_provisions_cache):
    assert up.build_change_comment(_update()) == "Begründung: Begruendung"


# --- Kosten ----------------------------------------------------------------------------------

def test_estimate_cost_usd_uses_model_pricing():
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
             "cache_creation_input_tokens": None, "cache_read_input_tokens": 1_000_000}
    assert up.estimate_cost_usd(usage, "claude-sonnet-5-5") == pytest.approx(2.00 + 10.00 + 0.20)
    assert up.estimate_cost_usd(usage, "unbekanntes-modell") == 0.0


# --- Word- und Mapping-Dateien ---------------------------------------------------------------

def test_extract_docx_text_includes_table_cells_and_skips_blank_paragraphs():
    from docx import Document

    doc = Document()
    doc.add_paragraph("Erster Absatz")
    doc.add_paragraph("   ")
    doc.add_paragraph("Zweiter Absatz")
    table = doc.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Text in Tabellenzelle"
    buf = io.BytesIO()
    doc.save(buf)

    text = up.extract_docx_text(buf)
    assert {"Erster Absatz", "Zweiter Absatz", "Text in Tabellenzelle"} <= set(text.splitlines())
    assert "" not in text.splitlines()


def test_load_mappings_from_path_upload_and_failure_modes(tmp_path):
    good = tmp_path / "m.json"
    good.write_text('{"1": "Neuer Text"}', encoding="utf-8")
    bad = tmp_path / "bad.json"
    bad.write_text("{kaputt", encoding="utf-8")

    assert up.load_programmatic_mappings(str(good)) == {"1": "Neuer Text"}
    assert up.load_programmatic_mappings(uploaded_file=io.BytesIO(b'{"2": "Upload"}')) == {"2": "Upload"}
    assert up.load_programmatic_mappings(str(bad)) == {}                        # Fehler werden verschluckt
    assert up.load_programmatic_mappings(str(tmp_path / "fehlt.json")) == {}
    assert up.load_programmatic_mappings() == {}


def test_shipped_mappings_file_is_a_flat_string_mapping():
    from goae.config import MAPPINGS_PATH

    data = json.loads(MAPPINGS_PATH.read_text(encoding="utf-8"))
    assert data and all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())


# --- analyze_avb_programmatic (ohne KI) ------------------------------------------------------

PROG_TEXT = "Die Ziffer 5 wird erstattet. Ziffer 05 gilt ebenfalls. Auch Ziffer 250 ist erfasst. Kein Bezug hier."


def test_programmatic_analysis_dedupes_codes_and_uses_mappings():
    updates = up.analyze_avb_programmatic(PROG_TEXT, "", mappings={"5": "Eigener Vorschlag"})["updates"]
    assert [u["related_goae_codes"] for u in updates] == [["5"], ["250"]]       # "05" wird als 5 erkannt
    assert updates[0]["proposed_text"] == "Eigener Vorschlag"
    assert "Hinweis" in updates[1]["proposed_text"]                              # generischer Pruefhinweis


def test_programmatic_updates_pass_the_deterministic_validation():
    updates = up.analyze_avb_programmatic(PROG_TEXT, "")["updates"]
    validated = up.validate_avb_updates(PROG_TEXT, updates)
    assert validated and all(v.valid for v in validated)


def test_programmatic_analysis_of_text_without_codes():
    assert up.analyze_avb_programmatic("Keine Ziffern hier.", "") == {"updates": []}


def test_programmatic_analysis_ignores_goz_references():
    text = "Zahnreinigung nach Ziffer 1040 GOZ wird erstattet."
    assert up.analyze_avb_programmatic(text, "")["updates"] == []


# --- GO-91: GOZ-Ziffern in der programmatischen Analyse ----------------------------------------

def test_ac_goz_01_goz_code_yields_no_programmatic_update():
    text = "Erstattet werden Ziffer 1040 GOZ und Ziffer 2060 der GOZ."
    assert up.analyze_avb_programmatic(text, "") == {"updates": []}


def test_ac_goz_02_goae_code_still_detected_next_to_goz_code():
    text = "Ziffer 5 GoÄ und Ziffer 1040 GOZ werden erstattet."
    updates = up.analyze_avb_programmatic(text, "")["updates"]
    assert len(updates) == 1
    assert updates[0]["related_goae_codes"] == ["5"]


@pytest.mark.parametrize("text", [
    "Ziffer 1040 GOZ wird erstattet.",
    "Ziffer 1040 der GOZ wird erstattet.",
    "Ziffer 1040 (GOZ) wird erstattet.",
    "Ziffer 1040 goz wird erstattet.",
    "Ziffer 5 GoÄ wird erstattet.",
    "Ziffer 5 analog zur GOZ wird erstattet.",
    "Ziffer 5. GOZ gilt nicht.",
    "Ziffer 1040 GoZ wird erstattet.",
])
def test_ac_goz_03_goz_rule_matches_coverage_check(text):
    from goae.avb.avb_coverage_check import extract_mentioned_codes

    updates = up.analyze_avb_programmatic(text, "")["updates"]
    found = {c for u in updates for c in u["related_goae_codes"]}
    assert found == extract_mentioned_codes(text)


@pytest.mark.parametrize("text", [
    "Ziffer 1040 GOZ wird erstattet. Ziffer 1040 GoÄ ebenfalls.",
    "Ziffer 1040 GOZ und Ziffer 1040 GoÄ werden erstattet.",
])
def test_ac_goz_02_same_code_as_goz_and_goae_yields_one_update(text):
    updates = up.analyze_avb_programmatic(text, "")["updates"]
    assert len(updates) == 1
    assert updates[0]["related_goae_codes"] == ["1040"]
