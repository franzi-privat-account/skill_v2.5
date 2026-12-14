"""
diff_viewer.py
--------------
Visueller Line-Diff zweier GoÄ-Textblöcke (z. B. alte vs. neue Fassung
einer Leistungsziffer). Rendering-Funktion wie bereitgestellt, unverändert
in der Diff-Logik, nur als importierbares Modul gekapselt.
"""

import difflib
import html as _html


def build_diff_html(original: str, custom: str) -> str:
    """Return an HTML string rendering a line-by-line unified diff."""
    orig_lines = original.splitlines()
    cust_lines = custom.splitlines()
    diff = list(difflib.ndiff(orig_lines, cust_lines))
    added = removed = 0
    rows = []
    for line in diff:
        tag = line[:2]
        text = _html.escape(line[2:])
        if tag == "+ ":
            added += 1
            rows.append(
                f'<div style="background:rgba(76,175,80,0.12);border-left:3px solid #39d98a;'
                f'padding:8px 12px;font-family:Segoe UI, sans-serif;font-size:0.9rem;line-height:1.55;'
                f'color:#dff8ea;white-space:pre-wrap;">+&nbsp;{text}</div>'
            )
        elif tag == "- ":
            removed += 1
            rows.append(
                f'<div style="background:rgba(244,67,54,0.12);border-left:3px solid #ff6b6b;'
                f'padding:8px 12px;font-family:Segoe UI, sans-serif;font-size:0.9rem;line-height:1.55;'
                f'color:#ffd6d6;white-space:pre-wrap;">-&nbsp;{text}</div>'
            )
        elif tag == "  ":
            rows.append(
                f'<div style="padding:8px 12px;font-family:Segoe UI, sans-serif;font-size:0.9rem;'
                f'line-height:1.55;color:#dfe8f4;white-space:pre-wrap;">&nbsp;&nbsp;{text}</div>'
            )
    body = "\n".join(rows) if rows else (
        '<div style="color:#dfe8f4;padding:20px;text-align:center;">'
        'Keine Unterschiede — der Abschnitt ist identisch.</div>'
    )
    stats = (
        f'<div style="display:flex;gap:18px;padding:10px 14px;background:#1a1c26;'
        f'border-bottom:1px solid rgba(255,255,255,0.08);font-family:Segoe UI, sans-serif;font-size:0.8rem;flex-wrap:wrap;">'
        f'<span style="color:#39d98a;">+{added} lines added</span>'
        f'<span style="color:#ff6b6b;">−{removed} lines removed</span>'
        f'<span style="color:#aebbd0;">{len(orig_lines)} → {len(cust_lines)} total lines</span>'
        f'</div>'
    )
    return (
        f'<div style="background:#0e1324;border:1px solid rgba(255,255,255,0.08);border-radius:10px;'
        f'overflow:hidden;margin-top:12px;box-shadow:inset 0 0 0 1px rgba(255,255,255,0.02);">'
        f'{stats}'
        f'<div style="max-height:360px;overflow-y:auto;padding:8px 0;background:#111a2d;">'
        f'{body}'
        f'</div></div>'
    )


def build_document_view_html(old_label: str, new_label: str, original: str, custom: str, code: str | None = None) -> str:
    """Render a document-like comparison panel with readable text blocks and a diff summary."""
    code_caption = f"<div style='font-size:0.78rem; color:#94a9c8; margin-bottom:8px; letter-spacing:0.04em; text-transform:uppercase;'>Ziffer {code}</div>" if code else ""
    return f"""
    <div style="background:#0f1830;border:1px solid rgba(255,255,255,0.08);border-radius:12px;padding:14px 14px 12px;margin-top:12px;box-shadow:inset 0 0 0 1px rgba(255,255,255,0.02);">
      {code_caption}<div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;">
        <div style="background:#111d35;border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:12px;min-height:220px;">
          <div style="font-size:0.76rem;color:#a7bade;letter-spacing:0.04em;margin-bottom:8px;text-transform:uppercase;">{_html.escape(old_label)}</div>
          <div style="font-family:Segoe UI, sans-serif;font-size:0.98rem;line-height:1.7;color:#dfe8f4;white-space:pre-wrap;">{_html.escape(original or '—')}</div>
        </div>
        <div style="background:#111d35;border:1px solid rgba(255,255,255,0.08);border-radius:10px;padding:12px;min-height:220px;">
          <div style="font-size:0.76rem;color:#a7bade;letter-spacing:0.04em;margin-bottom:8px;text-transform:uppercase;">{_html.escape(new_label)}</div>
          <div style="font-family:Segoe UI, sans-serif;font-size:0.98rem;line-height:1.7;color:#e8f8ff;white-space:pre-wrap;">{_html.escape(custom or '—')}</div>
        </div>
      </div>
      {build_diff_html(original, custom)}
    </div>
    """


def build_highlighted_document_html(full_text: str, excerpt: str, label: str = "Original-Dokument") -> str:
    """Rendert den kompletten Dokumenttext mit JEDEM Vorkommen von excerpt farblich
    markiert (<mark>) - fuer die Jump-to-Source-Ansicht: zeigt im Gesamtkontext, wo
    eine Klausel tatsaechlich herkommt, statt nur den isolierten Ausschnitt. Escaping
    erfolgt VOR dem Markieren getrennt pro Teilstueck, damit kein HTML aus dem
    Dokumenttext selbst injiziert werden kann."""
    excerpt_stripped = excerpt.strip()
    if not excerpt_stripped:
        body_html = _html.escape(full_text)
        n_hits = 0
    else:
        parts = full_text.split(excerpt)
        n_hits = len(parts) - 1
        mark_open = '<mark style="background:#ffd54a;color:#1a1200;padding:1px 2px;border-radius:2px;">'
        marked_excerpt = mark_open + _html.escape(excerpt) + "</mark>"
        body_html = marked_excerpt.join(_html.escape(p) for p in parts)
    return f"""
    <div style="background:#0f1830;border:1px solid rgba(255,255,255,0.08);border-radius:12px;padding:14px;margin-top:12px;box-shadow:inset 0 0 0 1px rgba(255,255,255,0.02);">
      <div style="font-size:0.76rem;color:#a7bade;letter-spacing:0.04em;margin-bottom:8px;text-transform:uppercase;">{_html.escape(label)} — {n_hits} Markierung(en)</div>
      <div style="max-height:420px;overflow-y:auto;font-family:Segoe UI, sans-serif;font-size:0.92rem;line-height:1.7;color:#dfe8f4;white-space:pre-wrap;">{body_html}</div>
    </div>
    """
