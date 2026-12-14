from types import SimpleNamespace

import pytest

from goae.avb import avb_requirements as ar
from goae.avb.avb_requirements import Requirement


def req(rid, title="Titel", text="Ein ausreichend langer Vorgabentext fuer die Pruefung.", **kw):
    return Requirement(id=rid, title=title, text=text, source=kw.pop("source", "quelle.docx"), **kw)


# --- parse_requirements ----------------------------------------------------------------------

def test_parse_with_ids_ignores_preamble_and_origin_hints():
    text = (
        "Deckblatt der Kundenvorgaben\n"
        "VG-01 Höchstsatz ersetzen\n"
        "Die Klausel muss dynamisch verweisen.\n"
        "Auch in allen Tarifen.\n"
        "[Herkunft - aus Gap-Analyse]\n"
        "VG-02: Zweite Vorgabe\n"
        "Text der zweiten Vorgabe.\n"
    )
    reqs = ar.parse_requirements(text, "v.docx")
    assert [r.id for r in reqs] == ["VG-01", "VG-02"]
    assert reqs[0].title == "Höchstsatz ersetzen"
    assert reqs[0].text == "Die Klausel muss dynamisch verweisen. Auch in allen Tarifen."
    assert reqs[1].title == "Zweite Vorgabe" and reqs[1].text == "Text der zweiten Vorgabe."
    assert all(r.source == "v.docx" for r in reqs)


def test_parse_id_without_title_uses_start_of_body_as_title():
    reqs = ar.parse_requirements("VG-01\nDer eigentliche Text steht in der Folgezeile.\n", "s")
    assert reqs[0].title == "Der eigentliche Text steht in der Folgezeile."


@pytest.mark.parametrize("line", ["[VG-05] Titel", "VG-05) Titel", "VG-05 - Titel", "VG-05. Titel"])
def test_parse_accepts_id_notations(line):
    assert ar.parse_requirements(line + "\nText\n", "s")[0].id == "VG-05"


def test_parse_without_ids_numbers_paragraphs_and_skips_short_ones():
    text = (
        "Erste Vorgabe, die lang genug ist um uebernommen zu werden.\n\n"
        "Zu kurz\n\n"
        "- Zweite Vorgabe als Aufzaehlung, ebenfalls lang genug.\n"
    )
    reqs = ar.parse_requirements(text, "s")
    assert [r.id for r in reqs] == ["V-01", "V-02"]
    assert reqs[1].text.startswith("Zweite Vorgabe")      # Aufzaehlungszeichen entfernt


def test_parse_empty_text_yields_nothing():
    assert ar.parse_requirements("", "s") == []


# --- merge / format --------------------------------------------------------------------------

def test_merge_makes_duplicate_ids_unique():
    a = [req("VG-01"), req("VG-02")]
    b = [req("VG-01"), req("VG-01")]
    assert [r.id for r in ar.merge_requirement_sets([a, b])] == ["VG-01", "VG-02", "VG-01b", "VG-01c"]


def test_merge_does_not_mutate_inputs():
    a = [req("VG-01")]
    ar.merge_requirement_sets([a, [req("VG-01")]])
    assert a[0].id == "VG-01"


def test_format_requirements_block_lists_ids_and_sorted_sources():
    block = ar.format_requirements_block([req("VG-01", source="b.docx"), req("VG-02", source="a.docx")])
    assert "Quelle(n): a.docx, b.docx" in block
    assert "Gueltige Vorgaben-IDs (nur diese verwenden): VG-01, VG-02" in block
    assert "[VG-01] Titel" in block


# --- check_requirement_refs ------------------------------------------------------------------

def test_requirement_status_matrix():
    reqs = [req("VG-01"), req("VG-02"), req("VG-03"), req("VG-04"), req("VG-05")]
    updates = [{"clause_reference": "§ 1", "applied_requirements": ["VG-01", "VG-03", "VG-99"]}]
    assessment = [
        {"requirement_id": "VG-03", "status": "angewendet", "comment": "ok"},
        {"requirement_id": "VG-04", "status": "angewendet"},                    # behauptet, aber nirgends genutzt
        {"requirement_id": "VG-05", "status": "widerspruch_zur_neuen_goae", "comment": "alt"},
    ]
    result = ar.check_requirement_refs(reqs, updates, assessment)
    status = {c.requirement.id: c.status for c in result["checks"]}
    assert status == {
        "VG-01": "angewendet",              # referenziert, ohne Modellbewertung
        "VG-02": "nicht_bewertet",          # weder referenziert noch bewertet
        "VG-03": "angewendet",
        "VG-04": "inkonsistent",
        "VG-05": "widerspruch_zur_neuen_goae",
    }
    assert result["unknown_refs"] == {"§ 1": ["VG-99"]}
    vg3 = next(c for c in result["checks"] if c.requirement.id == "VG-03")
    assert vg3.used_in == ["§ 1"] and vg3.comment == "ok"


def test_unknown_llm_status_falls_back_to_not_assessed():
    result = ar.check_requirement_refs([req("VG-01")], [], [{"requirement_id": "VG-01", "status": "erfunden"}])
    assert result["checks"][0].status == "nicht_bewertet"


def test_check_accepts_objects_as_well_as_dicts():
    update = SimpleNamespace(clause_reference="§ 2", applied_requirements=["VG-01"])
    result = ar.check_requirement_refs([req("VG-01")], [update], [])
    assert result["checks"][0].status == "angewendet" and result["checks"][0].used_in == ["§ 2"]


# --- IDs vergeben ----------------------------------------------------------------------------

@pytest.mark.parametrize("existing, expected", [
    ([], "VG-01"),
    (["VG-07", "VG-03"], "VG-08"),
    (["VG-007"], "VG-008"),                        # Stellenzahl bleibt erhalten
    (["A-01", "VG-01", "VG-09"], "VG-10"),         # haeufigstes Praefix gewinnt
    (["V-01"], "V-02"),
    (["ohne-Schema"], "VG-01"),
])
def test_next_requirement_id(existing, expected):
    assert ar.next_requirement_id([req(i) for i in existing]) == expected


def test_make_new_requirement_strips_model_generated_id_and_assigns_own():
    new = ar.make_new_requirement([req("VG-01")], "VG-08: Neuer Titel", "VG-08 Vorgabentext", "gap", "aus Gap")
    assert new.id == "VG-02"
    assert new.title == "Neuer Titel" and new.text == "Vorgabentext"
    assert (new.origin, new.note) == ("gap", "aus Gap")


def test_make_new_requirement_derives_title_from_text_when_missing():
    new = ar.make_new_requirement([], "", "Nur Text ohne Titel", "review", "")
    assert new.title == "Nur Text ohne Titel"


# --- static_checks ---------------------------------------------------------------------------

def test_static_checks_flag_old_mechanics_outside_quotes_only():
    flagged = ar.static_checks([req("VG-01", text="Es gilt weiterhin der 2,3-fache Satz als Höchstsatz im Vertrag.")])
    assert any("Faktor-Rahmen" in m for m in flagged["VG-01"])
    assert any("Höchstsatz-Mechanik" in m for m in flagged["VG-01"])


def test_static_checks_ignore_terms_inside_quotes():
    text = 'Der Begriff „Höchstsatz“ darf in der Klausel nicht mehr verwendet werden, so die Fachabteilung.'
    assert ar.static_checks([req("VG-01", text=text)]) == {}


def test_static_checks_short_duplicate_and_autonumbered_ids():
    findings = ar.static_checks([
        req("VG-01", text="kurz"),
        req("VG-02b"),
        req("V-03"),                               # Upload ohne ID im Dokument
        req("V-04", origin="gap"),                 # selbst vergebene ID ist ok
    ])
    assert any("kurze Vorgabe" in m for m in findings["VG-01"])
    assert any("doppelt vergeben" in m for m in findings["VG-02b"])
    assert any("automatisch nummeriert" in m for m in findings["V-03"])
    assert "V-04" not in findings


# --- Dateien ---------------------------------------------------------------------------------

def test_extract_text_decodes_common_encodings():
    assert ar.extract_requirements_text("a.txt", "Gebühr".encode("utf-8-sig")) == "Gebühr"
    assert ar.extract_requirements_text("a.md", "Gebühr".encode("cp1252")) == "Gebühr"
    assert ar.extract_requirements_text("a.txt", b"plain") == "plain"


def test_requirements_docx_round_trips_through_the_parser():
    original = [
        req("VG-01", "Höchstsatz ersetzen", "Dynamisch auf die jeweils geltende GoÄ verweisen."),
        req("VG-02", "Faktor", "Nur individuell vereinbarte Faktoren verwenden.", origin="gap", note="aus Gap-Analyse"),
    ]
    docx_bytes = ar.build_requirements_docx(original)
    parsed = ar.parse_requirements(ar.extract_requirements_text("v.docx", docx_bytes), "v.docx")
    assert [(r.id, r.title, r.text) for r in parsed] == [(r.id, r.title, r.text) for r in original]
