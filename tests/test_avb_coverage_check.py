import pytest

from goae.avb.avb_coverage_check import check_coverage, extract_mentioned_codes

V_OLD, V_NEW = "OLD", "NEW"


@pytest.mark.parametrize("text, expected", [
    ("gemaess Ziffer 5 und Ziffer 250a", {"5", "250a"}),
    ("ziffer 7 (klein geschrieben)", {"7"}),
    ("Ziffer 1040 GOZ", set()),                      # Zahnaerzte-Gebuehrenordnung, keine GoÄ-Ziffer
    ("Ziffer 1040 der GOZ", set()),
    ("Ziffer 1040 (GOZ)", set()),
    ("Ziffer 1040 GOÄ", {"1040"}),
    ("Ziffer 5 GOZ und Ziffer 6 GOÄ", {"6"}),
    ("Keine Ziffern hier. Paragraph 5.", set()),
    ("Ziffer 12345", set()),                        # mehr als 4 Stellen ist keine Leistungsziffer
])
def test_extract_mentioned_codes(text, expected):
    assert extract_mentioned_codes(text) == expected


@pytest.fixture
def versions(make_db):
    make_db(V_OLD, [("1", "Beratung", 5.0, "K"), ("2", "Untersuchung", 5.0, "K"), ("3", "Gestrichen", 5.0, "K")])
    make_db(V_NEW, [("1", "Beratung", 5.0, "K"), ("2", "Untersuchung neu", 5.0, "K")])


def test_coverage_reports_missed_codes_and_ratio(versions):
    text = "Ziffer 1 und Ziffer 2 sowie Ziffer 77 sind relevant."
    updates = [{"related_goae_codes": ["1"], "reasoning": ""}, {"related_goae_codes": ["2"], "reasoning": ""}]
    report = check_coverage(text, updates, V_OLD, V_NEW)
    assert report.mentioned_codes == {"1", "2", "77"}
    assert report.addressed_codes == {"1", "2"}
    assert report.missed_codes == {"77"}
    assert report.coverage_ratio == pytest.approx(2 / 3)


def test_coverage_ratio_is_one_when_nothing_is_mentioned(versions):
    report = check_coverage("Kein Bezug zu Ziffern.", [], V_OLD, V_NEW)
    assert report.coverage_ratio == 1.0
    assert report.missed_codes == set() and report.factual_errors == []


def test_unknown_code_is_flagged_as_probable_hallucination(versions):
    report = check_coverage("Ziffer 1", [{"related_goae_codes": ["999"], "reasoning": "x"}], V_OLD, V_NEW)
    assert any("999" in e and "existiert in keiner" in e for e in report.factual_errors)


def test_unchanged_claim_contradicted_by_database(versions):
    updates = [
        {"related_goae_codes": ["2"], "reasoning": "Ziffer bleibt unverändert."},      # Text hat sich geaendert
        {"related_goae_codes": ["3"], "reasoning": "Ziffer unveraendert."},           # in neuer GoÄ gestrichen
        {"related_goae_codes": ["1"], "reasoning": "Ziffer unverändert."},            # stimmt tatsaechlich
    ]
    errors = check_coverage("", updates, V_OLD, V_NEW).factual_errors
    assert any("Ziffer 2" in e and "geändert" in e for e in errors)
    assert any("Ziffer 3" in e and "gestrichen" in e for e in errors)
    assert not any("Ziffer 1:" in e for e in errors)


def test_update_without_reasoning_does_not_crash(versions):
    report = check_coverage("", [{"related_goae_codes": ["1"], "reasoning": None}], V_OLD, V_NEW)
    assert report.factual_errors == []
