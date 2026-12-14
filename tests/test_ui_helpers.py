"""Reine HTML-Erzeugung (kein Streamlit noetig)."""
from goae.ui import diff_viewer as dv


def test_diff_counts_added_and_removed_lines():
    html = dv.build_diff_html("a\nb", "a\nc")
    assert "+1 lines added" in html
    assert "−1 lines removed" in html
    assert "2 → 2 total lines" in html


def test_identical_text_has_no_changes():
    html = dv.build_diff_html("a\nb", "a\nb")
    assert "+0 lines added" in html and "−0 lines removed" in html


def test_two_empty_texts_show_identical_message():
    assert "Keine Unterschiede" in dv.build_diff_html("", "")


def test_diff_escapes_html_in_content():
    html = dv.build_diff_html("harmlos", "<script>alert(1)</script>")
    assert "&lt;script&gt;" in html
    assert "<script>" not in html


def test_document_view_shows_labels_code_and_placeholder_for_empty_side():
    html = dv.build_document_view_html("GoÄ 2023", "Entwurf 2026", "", "neuer Text", code="410")
    assert "GoÄ 2023" in html and "Entwurf 2026" in html
    assert "Ziffer 410" in html
    assert "—" in html                       # leere Seite wird als Strich dargestellt


def test_document_view_without_code_has_no_code_caption():
    assert "Ziffer " not in dv.build_document_view_html("a", "b", "x", "y")


def test_highlight_marks_every_occurrence_and_counts_them():
    html = dv.build_highlighted_document_html("Alpha Beta Alpha Gamma", "Alpha")
    assert html.count("<mark") == 2
    assert "2 Markierung(en)" in html


def test_highlight_escapes_document_text_and_label():
    html = dv.build_highlighted_document_html("<b>fett</b> Treffer", "Treffer", label="<i>Label</i>")
    assert "&lt;b&gt;fett&lt;/b&gt;" in html
    assert "&lt;i&gt;Label&lt;/i&gt;" in html
    assert "<b>" not in html and "<i>" not in html


def test_highlight_with_blank_excerpt_marks_nothing():
    html = dv.build_highlighted_document_html("Text", "   ")
    assert "<mark" not in html and "0 Markierung(en)" in html
