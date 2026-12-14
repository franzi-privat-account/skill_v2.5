"""
avb_requirements.py
--------------------
Kundenvorgaben (fachliche Anforderungen / Richtlinien aus Fachbereich und Rechtsabteilung)
fuer die AVB-Umformulierung.

Ablauf:
1. extract_requirements_text() liest das hochgeladene Vorgabendokument (.docx/.txt/.md/.pdf).
2. parse_requirements() zerlegt den Text in einzelne Vorgaben mit eindeutiger ID
   (z.B. "VG-03"). Hat das Dokument keine IDs, werden Absaetze automatisch als V-01, V-02 ...
   nummeriert, damit Claude jede Vorgabe eindeutig referenzieren kann.
3. format_requirements_block() baut daraus den Prompt-Block fuer den Updater (Agent 2).
4. check_requirement_refs() prueft die Antwort deterministisch gegen: existieren die
   referenzierten IDs? Wie oft wird jede Vorgabe TATSAECHLICH in Klauseln angewendet
   (gezaehlt, nicht vom Modell behauptet)? Passen Status-Bewertung und Nutzung zusammen?
   Damit gilt auch hier: Claude schlaegt vor, Code prueft nach.
"""

import io
import os
import re
from dataclasses import dataclass, replace
from typing import Optional

ID_PATTERN = re.compile(r"^\s*\[?([A-ZÄÖÜ]{1,5}-\d{1,3})\]?\s*[:.)\-–—]?\s*(.*)$")

STATUS_LABELS = {
    "angewendet": "✅ angewendet",
    "nicht_einschlaegig": "⚪ nicht einschlägig",
    "widerspruch_zur_neuen_goae": "🔴 Widerspruch zur neuen GoÄ",
    "inkonsistent": "🟠 inkonsistent (als angewendet bewertet, aber in keiner Klausel referenziert)",
    "nicht_bewertet": "⚫ nicht bewertet",
}


@dataclass
class Requirement:
    id: str
    title: str
    text: str
    source: str
    origin: str = "upload"   # upload | gap | revised | review
    note: str = ""           # z.B. "aus Gap-Analyse ERGO_Original.docx"


def extract_requirements_text(name: str, raw_bytes: bytes) -> str:
    """Liest den Rohtext eines Vorgabendokuments."""
    lower = name.lower()
    if lower.endswith(".docx"):
        from goae.avb.avb_updater import extract_docx_text

        return extract_docx_text(io.BytesIO(raw_bytes))
    if lower.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw_bytes))
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def parse_requirements(text: str, source: str) -> list[Requirement]:
    """Zerlegt den Vorgabentext in einzelne Vorgaben.

    Variante A (bevorzugt): Zeilen, die mit einer ID wie "VG-03" beginnen, starten eine neue
    Vorgabe. Der Rest dieser Zeile ist der Titel, die Folgezeilen bis zur naechsten ID der Text.
    Text vor der ersten ID (Deckblatt, Praeambel) wird ignoriert.
    Variante B (Fallback, keine IDs gefunden): jeder nicht-leere Absatz mit mehr als
    25 Zeichen wird eine eigene Vorgabe (V-01, V-02, ...)."""
    lines = [l.rstrip() for l in text.splitlines()]
    reqs: list[Requirement] = []
    current: Optional[dict] = None

    for line in lines:
        m = ID_PATTERN.match(line)
        if m:
            if current:
                reqs.append(_finish(current, source))
            current = {"id": m.group(1), "title": m.group(2).strip(), "body": []}
        elif current is not None and line.strip():
            if re.match(r"^\s*\[.*\]\s*$", line):
                continue  # Herkunftshinweis aus build_requirements_docx, kein Vorgabentext
            current["body"].append(line.strip())
    if current:
        reqs.append(_finish(current, source))

    if reqs:
        return reqs

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n(?=\s*[-•■*]\s)", text) if len(p.strip()) > 25]
    if len(paragraphs) <= 1:
        paragraphs = [l.strip() for l in lines if len(l.strip()) > 25]
    out = []
    for i, p in enumerate(paragraphs, 1):
        p = re.sub(r"^\s*[-•■*]\s*", "", p)
        title = p.split("\n", 1)[0][:80]
        out.append(Requirement(id=f"V-{i:02d}", title=title, text=" ".join(p.split()), source=source))
    return out


def _finish(cur: dict, source: str) -> Requirement:
    title = cur["title"]
    body = " ".join(cur["body"]).strip()
    if not title and body:
        title = body[:80]
    return Requirement(id=cur["id"], title=title, text=body, source=source)


def merge_requirement_sets(sets: list[list[Requirement]]) -> list[Requirement]:
    """Fuehrt Vorgaben aus mehreren Dateien zusammen; doppelte IDs bekommen ein Suffix
    (VG-01 -> VG-01b), damit jede Referenz eindeutig bleibt."""
    seen: set[str] = set()
    merged: list[Requirement] = []
    for reqs in sets:
        for r in reqs:
            rid = r.id
            suffix = ord("b")
            while rid in seen:
                rid = f"{r.id}{chr(suffix)}"
                suffix += 1
            seen.add(rid)
            merged.append(replace(r, id=rid))
    return merged


def format_requirements_block(reqs: list[Requirement]) -> str:
    """Prompt-Block fuer den Updater."""
    sources = sorted({r.source for r in reqs})
    lines = [
        "VERBINDLICHE KUNDENVORGABEN (vom Kunden mitgeliefert: Fachbereich / Rechtsabteilung)",
        f"Quelle(n): {', '.join(sources)}",
        f"Gueltige Vorgaben-IDs (nur diese verwenden): {', '.join(r.id for r in reqs)}",
        "",
    ]
    for r in reqs:
        lines.append(f"[{r.id}] {r.title}")
        if r.text:
            lines.append(f"    {r.text}")
        lines.append("")
    return "\n".join(lines).rstrip()


@dataclass
class RequirementCheck:
    requirement: Requirement
    status: str            # Schluessel aus STATUS_LABELS
    llm_status: str        # was das Modell gesagt hat ("" wenn keine Bewertung)
    used_in: list          # clause_reference der Klauseln, die die Vorgabe referenzieren
    comment: str


def check_requirement_refs(reqs: list[Requirement], updates: list, assessment: list) -> dict:
    """Deterministischer Gegencheck der Vorgaben-Referenzen.

    updates: rohe Update-Dicts oder ValidatedUpdate-Objekte.
    Liefert {"checks": [RequirementCheck], "unknown_refs": {clause_reference: [ids]}}."""
    valid_ids = {r.id for r in reqs}
    used_in: dict[str, list] = {r.id: [] for r in reqs}
    unknown: dict[str, list] = {}

    for u in updates:
        ref = _get(u, "clause_reference", "")
        for rid in _get(u, "applied_requirements", []) or []:
            rid = str(rid).strip()
            if rid in valid_ids:
                used_in[rid].append(ref)
            else:
                unknown.setdefault(ref, []).append(rid)

    by_id = {}
    for a in assessment or []:
        rid = str(a.get("requirement_id", "")).strip()
        if rid in valid_ids:
            by_id[rid] = a

    checks = []
    for r in reqs:
        a = by_id.get(r.id)
        llm_status = a.get("status", "") if a else ""
        comment = a.get("comment", "") if a else ""
        if not a:
            status = "angewendet" if used_in[r.id] else "nicht_bewertet"
        elif llm_status == "angewendet" and not used_in[r.id]:
            status = "inkonsistent"
        else:
            status = llm_status if llm_status in STATUS_LABELS else "nicht_bewertet"
        checks.append(RequirementCheck(r, status, llm_status, used_in[r.id], comment))

    return {"checks": checks, "unknown_refs": unknown}


def _get(obj, key, default):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Pflege der Richtlinien-Liste (Reiter "Richtlinien")
# ---------------------------------------------------------------------------

_LEADING_ID = re.compile(r"^\s*\[?[A-ZÄÖÜ]{1,5}-\d{1,3}\]?\s*[:.)\-–—]?\s*")


def next_requirement_id(reqs: list[Requirement]) -> str:
    """Naechste freie ID im Schema der vorhandenen Richtlinien (VG-07 -> VG-08)."""
    counts: dict[str, int] = {}
    max_num: dict[str, int] = {}
    width: dict[str, int] = {}
    for r in reqs:
        m = re.match(r"^([A-ZÄÖÜ]{1,5})-(\d{1,3})", r.id)
        if not m:
            continue
        pre, num = m.group(1), m.group(2)
        counts[pre] = counts.get(pre, 0) + 1
        max_num[pre] = max(max_num.get(pre, 0), int(num))
        width[pre] = max(width.get(pre, 0), len(num))
    if counts:
        pre = max(counts, key=counts.get)
        n, w = max_num[pre], width[pre]
    else:
        pre, n, w = "VG", 0, 2
    existing = {r.id for r in reqs}
    n += 1
    while f"{pre}-{n:0{w}d}" in existing:
        n += 1
    return f"{pre}-{n:0{w}d}"


def make_new_requirement(reqs: list[Requirement], title: str, text: str, origin: str, note: str) -> Requirement:
    """Neue Richtlinie, z.B. aus einem angenommenen Gap-Vorschlag. Eine vom Modell vorangestellte
    ID ('VG-08: ...') wird entfernt - die ID vergibt der Code."""
    text = _LEADING_ID.sub("", text.strip())
    title = _LEADING_ID.sub("", title.strip()) or text[:80]
    return Requirement(id=next_requirement_id(reqs), title=title, text=text,
                       source="Ergänzung (GoÄ Intelligence Layer)", origin=origin, note=note)


ORIGIN_LABELS = {
    "upload": "",
    "gap": "🆕 aus Gap-Analyse übernommen",
    "review": "🆕 aus Richtlinien-Prüfung übernommen",
    "revised": "✏️ überarbeitet",
}


# ---------------------------------------------------------------------------
# Pruefung der Richtlinien auf Richtigkeit
# ---------------------------------------------------------------------------

# Begriffe/Muster der ALTEN GoÄ-Mechanik. Zitate werden vorher entfernt: eine Richtlinie, die
# einen Begriff gerade VERBIETET ("'Höchstsatz' nicht mehr verwenden"), ist nicht veraltet.
_OLD_MECHANIC = [
    (re.compile(r"\b\d+[,.]\d+\s*-?\s*fach", re.I),
     "Schwellenwert/Faktor-Rahmen der alten GoÄ (z. B. 2,3-fach) – die neue GoÄ hat feste Gebührensätze statt eines Faktor-Rahmens."),
    (re.compile(r"Regelhöchstsatz|Höchstsätz|Höchstsatz", re.I),
     "Höchstsatz-Mechanik der alten GoÄ (§ 5) – entfällt in der neuen GoÄ."),
    (re.compile(r"Punktwert|Punktzahl", re.I),
     "Punktwert-/Punktzahl-Berechnung der alten GoÄ – die neue GoÄ weist Eurobeträge direkt aus."),
    (re.compile(r"Steigerungsfaktor|Steigerungssatz", re.I),
     "Steigerungsfaktor-Rahmen der alten GoÄ – neu gibt es nur noch den individuell vereinbarten Faktor (§ 2)."),
    (re.compile(r"amtlichen? deutschen Gebührenordnung", re.I),
     "Statischer Verweis (amtliche deutsche Gebührenordnung) – dynamischer Verweis empfohlen."),
]
_QUOTED = re.compile(r"„[^“”\"]*[“”\"]|\"[^\"]*\"|“[^”]*”|»[^«]*«")


def static_checks(reqs: list[Requirement]) -> dict[str, list[str]]:
    """Deterministische Plausibilitaetspruefung ohne KI: veraltete GoÄ-Mechanik ausserhalb von
    Zitaten, sehr kurze Vorgaben, automatisch vergebene oder umbenannte IDs."""
    findings: dict[str, list[str]] = {}
    for r in reqs:
        out = []
        body = _QUOTED.sub(" ", f"{r.title} {r.text}")
        for pattern, msg in _OLD_MECHANIC:
            if pattern.search(body):
                out.append(msg)
        if len(r.text.strip()) < 40:
            out.append("Sehr kurze Vorgabe – möglicherweise nicht eindeutig genug für eine einheitliche Umformulierung.")
        if re.search(r"\d[a-z]$", r.id):
            out.append("ID war doppelt vergeben und wurde automatisch eindeutig gemacht.")
        if r.id.startswith("V-") and r.origin == "upload":
            out.append("Keine ID im Dokument – automatisch nummeriert.")
        if out:
            findings[r.id] = out
    return findings


REVIEW_TOOL_SCHEMA = {
    "name": "review_requirements",
    "strict": True,
    "description": "Reviews customer guidelines for AVB rewording against the new GOÄ.",
    "input_schema": {
        "type": "object",
        "properties": {
            "reviews": {
                "type": "array",
                "description": "Exactly one entry per provided guideline ID.",
                "items": {
                    "type": "object",
                    "properties": {
                        "requirement_id": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": [
                                "konsistent",
                                "widerspruch_zur_neuen_goae",
                                "widerspruch_zu_anderer_vorgabe",
                                "unklar_oder_unvollstaendig",
                            ],
                        },
                        "finding": {"type": "string", "description": "German, 1-2 concrete sentences."},
                        "suggested_revision": {
                            "type": "string",
                            "description": "German: corrected full wording of the guideline; '' if status is 'konsistent'.",
                        },
                    },
                    "required": ["requirement_id", "status", "finding", "suggested_revision"],
                    "additionalProperties": False,
                },
            },
            "missing_topics": {
                "type": "array",
                "description": "GOÄ reform topics relevant for AVB wording that no guideline covers.",
                "items": {
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string"},
                        "reason": {"type": "string", "description": "German: why it matters."},
                        "suggested_requirement_text": {"type": "string", "description": "German wording for a new guideline."},
                    },
                    "required": ["topic", "reason", "suggested_requirement_text"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["reviews", "missing_topics"],
        "additionalProperties": False,
    },
}

REVIEW_SYSTEM = """Du pruefst fachliche Richtlinien (Vorgaben aus Fachbereich und Rechtsabteilung eines
privaten Krankenversicherers), nach denen Allgemeine Versicherungsbedingungen (AVB) an die NEUE GOÄ
angepasst werden sollen. Bewerte jede Richtlinie genau einmal:
- 'widerspruch_zur_neuen_goae': die Richtlinie setzt noch die alte GOÄ-Mechanik voraus (Punktwert,
  Faktor-Rahmen 1,0-3,5, Regelhoechstsatz 2,3, Begruendungspflicht erst ab Schwellenwert usw.) und
  wuerde bei Anwendung zu fachlich falschen AVB-Texten fuehren. Achtung: eine Richtlinie, die einen
  alten Begriff gerade VERBIETET oder ersetzt, ist konsistent.
- 'widerspruch_zu_anderer_vorgabe': die Richtlinie widerspricht einer anderen Richtlinie (ID nennen).
- 'unklar_oder_unvollstaendig': so vage oder eng gefasst, dass sie nicht einheitlich anwendbar ist
  (z.B. Geltungsbereich unklar).
- sonst 'konsistent'.
Fuer jede nicht konsistente Richtlinie: korrigierte, vollstaendige Neufassung in 'suggested_revision'.
Zusaetzlich 'missing_topics': Reform-Themen aus der Paragraphen-Zusammenfassung, die fuer AVB-Texte
relevant sind, aber von keiner Richtlinie abgedeckt werden - jeweils mit Formulierungsvorschlag fuer
eine neue Richtlinie (ohne ID, die vergibt das System).
Halte deine Ueberlegungen knapp. Erfinde keine Richtlinien. Dies ist ein Entwurf fuer die fachliche
Pruefung, keine Rechtsberatung. Rufe ausschliesslich das Tool 'review_requirements' auf."""

REVIEW_STATUS_LABELS = {
    "konsistent": "✅ konsistent",
    "widerspruch_zur_neuen_goae": "🔴 Widerspruch zur neuen GoÄ",
    "widerspruch_zu_anderer_vorgabe": "🟠 Widerspruch zu anderer Richtlinie",
    "unklar_oder_unvollstaendig": "🟡 unklar / unvollständig",
}


def review_requirements_llm(reqs: list[Requirement], api_key: Optional[str] = None) -> dict:
    """KI-Pruefung der Richtlinien gegen die neue GoÄ (verifizierte Paragraphen-Zusammenfassung als
    Kontext). Das Ergebnis wird deterministisch gegen die vorhandenen IDs abgeglichen."""
    import anthropic

    from goae.core import llm_logger
    from goae.avb.avb_updater import build_general_provisions_summary

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    system = [
        {"type": "text", "text": REVIEW_SYSTEM},
        {"type": "text", "text": build_general_provisions_summary()},
    ]
    with llm_logger.run("Richtlinien-Prüfung", requirements=len(reqs)):
        response, block = llm_logger.call_tool(
            client, "Richtlinien-Prüfung",
            tool=REVIEW_TOOL_SCHEMA, system=system,
            messages=[{"role": "user", "content": format_requirements_block(reqs)}],
            max_tokens=32000, effort="medium",
        )
    if block is None:
        raise RuntimeError("Die KI hat keine Prüfung der Richtlinien zurückgegeben.")
    data = llm_logger.parse_tool_input(block, REVIEW_TOOL_SCHEMA)
    valid_ids = {r.id for r in reqs}
    reviews = {}
    for rv in data.get("reviews", []):
        rid = str(rv.get("requirement_id", "")).strip()
        if rid in valid_ids:
            reviews[rid] = rv
    return {
        "reviews": reviews,
        "missing_topics": data.get("missing_topics", []),
        "unreviewed": [r.id for r in reqs if r.id not in reviews],
    }


def build_requirements_docx(reqs: list[Requirement]) -> bytes:
    """Aktualisiertes Richtlinien-Dokument. Das Format (ID + Titel als Zeile, Text darunter) ist mit
    parse_requirements() wieder einlesbar; Herkunftshinweise stehen in eckigen Klammern."""
    from datetime import date
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading("Fachliche Vorgaben zur Umstellung der AVB auf die neue GOÄ", level=0)
    p = doc.add_paragraph()
    r = p.add_run(
        f"Aktualisierter Stand vom {date.today().strftime('%d.%m.%Y')} – Entwurf. Ergänzungen und "
        "Überarbeitungen durch den GoÄ Intelligence Layer sind gekennzeichnet und fachlich freizugeben."
    )
    r.italic = True
    r.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
    for req in reqs:
        h = doc.add_paragraph()
        hr = h.add_run(f"{req.id} {req.title}")
        hr.bold = True
        hr.font.size = Pt(12)
        doc.add_paragraph(req.text)
        label = ORIGIN_LABELS.get(req.origin, "")
        if label:
            mark = doc.add_paragraph()
            mr = mark.add_run(f"[{label.split(' ', 1)[-1]}{' – ' + req.note if req.note else ''}]")
            mr.italic = True
            mr.font.size = Pt(9)
            mr.font.color.rgb = RGBColor(0x00, 0x58, 0xAB)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
