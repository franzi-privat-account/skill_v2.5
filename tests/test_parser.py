import pytest

from goae.core import parser

NEW_GOAE = """\
B - Grundleistungen | Beratungen
1 Beratung, auch mittels Telekommunikation 14,11 €
  Zusatzzeile zur Ziffer 1
- Seite 1 von 9 -
5a Zuschlag fuer besondere Umstaende 3,00 €
"""

LEGACY_GOAE = """\
I. Allgemeine Beratungen und Untersuchungen
1 Beratung - auch mittels Fernsprecher 80 4,66
250 Blutentnahme mittels Spritze 40 2,33
"""


def _by_code(chunks):
    return {c.code: c for c in chunks}


# --- parse_goae_text -------------------------------------------------------------------------

def test_parses_new_format_with_euro_fees_and_chapter():
    chunks = _by_code(parser.parse_goae_text(NEW_GOAE))
    assert list(chunks) == ["1", "5a"]
    c1 = chunks["1"]
    assert c1.fee_value == pytest.approx(14.11) and c1.fee_currency == "EUR"
    assert c1.chapter == "B - Grundleistungen | Beratungen"
    assert chunks["5a"].fee_value == pytest.approx(3.00)


def test_block_text_keeps_continuation_lines_but_drops_page_boilerplate():
    c1 = _by_code(parser.parse_goae_text(NEW_GOAE))["1"]
    assert "Zusatzzeile zur Ziffer 1" in c1.raw_text
    assert "Seite 1 von 9" not in c1.raw_text


def test_parses_legacy_format_with_trailing_fee_and_roman_chapter():
    chunks = _by_code(parser.parse_goae_text(LEGACY_GOAE))
    assert chunks["250"].fee_value == pytest.approx(2.33)
    assert chunks["250"].fee_currency == "DM_OR_EUR_LEGACY"
    assert chunks["250"].chapter.startswith("I. Allgemeine Beratungen")


def test_entry_without_fee_is_discarded_as_running_text():
    text = "1 Beratung 4,66 €\n7 Allgemeiner Fliesstext ohne Betrag\n"
    assert [c.code for c in parser.parse_goae_text(text)] == ["1"]


def test_numbered_enumeration_with_dot_is_not_an_entry():
    text = "3. Die Leistungen nach Absatz 1 sind 14,11 € wert\n"
    assert parser.parse_goae_text(text) == []


def test_empty_input_yields_no_chunks():
    assert parser.parse_goae_text("") == []


@pytest.mark.parametrize("block, expected_value, expected_currency", [
    ("1 Beratung 14,11 €", 14.11, "EUR"),
    ("1 Beratung 80 4,66", 4.66, "DM_OR_EUR_LEGACY"),
    ("1 Beratung ohne Betrag", None, None),
    ("", None, None),
])
def test_extract_fee(block, expected_value, expected_currency):
    value, currency = parser._extract_fee(block)
    assert currency == expected_currency
    if expected_value is None:
        assert value is None
    else:
        assert value == pytest.approx(expected_value)


# --- parse_general_provisions ----------------------------------------------------------------

GENERAL = """\
B - Grundleistungen | Allgemeine Bestimmungen
Allgemeine Bestimmungen
Satz eins der Bestimmung.
\fB - Grundleistungen | Allgemeine Bestimmungen
Satz zwei nach dem Seitenumbruch.
C - Sonstiges | Teil
1 Irgendeine Ziffer 3,00 €
"""


def test_general_provisions_merge_repeated_page_headers_into_one_chunk():
    chunks = parser.parse_general_provisions(GENERAL)
    assert [c.code for c in chunks] == ["ALLG_B"]
    body = chunks[0].raw_text
    assert "Satz eins" in body and "Satz zwei" in body
    assert "Allgemeine Bestimmungen" not in body          # Kopfzeilen und Zwischenueberschrift entfernt
    assert chunks[0].fee_value is None and chunks[0].fee_currency is None


def test_general_provisions_ignore_regular_chapters_and_empty_sections():
    only_regular = "C - Sonstiges | Teil\n1 Ziffer 3,00 €\n"
    assert parser.parse_general_provisions(only_regular) == []
    empty_section = "B - Grundleistungen | Allgemeine Bestimmungen\nC - Sonstiges | Teil\n"
    assert parser.parse_general_provisions(empty_section) == []


# --- qa_report -------------------------------------------------------------------------------

def _chunk(code):
    return parser.GoaeChunk(code=code, chapter="", raw_text="t", fee_value=1.0, fee_currency="EUR",
                            start_line=0, end_line=1)


def test_qa_report_flags_duplicates_gaps_and_range():
    report = parser.qa_report([_chunk(c) for c in ["1", "2", "2", "5", "5a", "500"]])
    assert report["total_chunks"] == 6
    assert report["unique_codes"] == 5
    assert report["duplicate_codes"] == ["2"]
    assert (report["min_code"], report["max_code"]) == (1, 500)
    assert (2, 5) in report["suspicious_small_gaps"]
    assert all(b - a <= 20 for a, b in report["suspicious_small_gaps"])   # grosse Spruenge sind normal


def test_qa_report_on_empty_input():
    report = parser.qa_report([])
    assert report["total_chunks"] == 0 and report["min_code"] is None and report["max_code"] is None
