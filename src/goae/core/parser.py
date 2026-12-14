"""
goae_parser.py
--------------
Zerlegt GoÄ-Volltext (alte, gesetzliche Fassung ODER neuer Referentenentwurf)
in einzelne Leistungsziffer-Chunks statt das gesamte Dokument als Kontext zu laden.

Warum Chunking statt Vektor-DB?
Die Zuordnung "welcher Text gehört zu Ziffer X" ist bei der GoÄ nicht semantisch
unscharf, sondern strukturell exakt (Ziffer -> Legende -> Gebühr -> Abrechnungs-
bestimmungen). Ein deterministischer, code-basierter Lookup (SQLite, exact match)
ist hier robuster, günstiger und auditierbar als Embedding-Suche. Für Freitext-
Recherche ("welche Ziffer deckt X ab") ergänzen wir zusätzlich eine SQLite FTS5
Volltextsuche - siehe goae_db.py.

Format-Unterschiede der beiden Quellen:
- ALT (gesetze-im-internet.de, §-Text): "1 Beratung ... 80 9,12" (Ziffer, Text,
  Punktzahl, Betrag in einer Zeile oder folgend); Kapitel-Header wie
  "I. Allgemeine Beratungen und Untersuchungen".
- NEU (Referentenentwurf GOÄneu): Tabellenformat "Nummer  Titel/Zusatz/
  Abrechnungsbestimmung  Gebührensatz"; Kapitel-Header wie
  "B - Grundleistungen, Allgemeinmedizin | I. Allgemeine Beratungen ...".

Der Parser ist Regex-/Heuristik-basiert. Bei 1049 Seiten Rechtstext ist 100%
Trennschärfe nicht garantiert (siehe QA-Report in ingest_goae.py) - daher immer
mit Stichprobenprüfung durch den Fachbereich freigeben lassen, bevor
die DB produktiv für Audits verwendet wird.
"""

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class GoaeChunk:
    code: str
    chapter: str
    raw_text: str
    fee_value: Optional[float]
    fee_currency: Optional[str]
    start_line: int
    end_line: int


# Zeilen, die als Fußzeilen/Kopfzeilen-Rauschen ignoriert werden
_BOILERPLATE_PATTERNS = [
    re.compile(r"^Ein Service des Bundesministerium"),
    re.compile(r"^sowie des Bundesamts für Justiz"),
    re.compile(r"^- Seite \d+ von \d+ -$"),
    re.compile(r"^Entwurf GOÄ\s+© Copyright"),
    re.compile(r"^\f?$"),
]

# Kapitel-Header-Muster
_CHAPTER_PATTERNS = [
    re.compile(r"^\f?([A-Z]\s*-\s*.+\|.+)$"),          # neue GOÄ: "B - Titel | Untertitel"
    re.compile(r"^([IVXLC]+\.\s+[A-ZÄÖÜ].{3,80})$"),    # alte GOÄ: "I. Allgemeine Beratungen..."
]

# Start einer Leistungsziffer: Zahl (+ optional Buchstabe) OHNE Punkt danach,
# gefolgt von mind. 1 Leerzeichen und einem Großbuchstaben (Legendentext).
# Der fehlende Punkt grenzt das von nummerierten Aufzählungen im Fließtext ab
# (dort steht z. B. "3.   Die Leistungen ...").
_ENTRY_START = re.compile(r"^(\d{1,5}[a-z]?)\s{1,}(?=[A-ZÄÖÜ(])")

# Gebühr im Text: "14,11 €" (neu) oder "9,12" am Zeilenende nach Punktzahl (alt, DM/EUR)
_FEE_EUR = re.compile(r"(\d{1,4},\d{2})\s*€")
_FEE_TRAILING_NUMBER = re.compile(r"(\d{1,4},\d{2})\s*$")


def _is_boilerplate(line: str) -> bool:
    return any(p.match(line) for p in _BOILERPLATE_PATTERNS)


def _match_chapter(line: str) -> Optional[str]:
    for pat in _CHAPTER_PATTERNS:
        m = pat.match(line.strip("\f"))
        if m:
            return m.group(1).strip()
    return None


def _extract_fee(block_text: str) -> tuple[Optional[float], Optional[str]]:
    m = _FEE_EUR.search(block_text)
    if m:
        return float(m.group(1).replace(",", ".")), "EUR"
    # altes Format: letzte Zahl mit Komma in der ersten Zeile des Blocks
    first_line = block_text.splitlines()[0] if block_text else ""
    m = _FEE_TRAILING_NUMBER.search(first_line)
    if m:
        return float(m.group(1).replace(",", ".")), "DM_OR_EUR_LEGACY"
    return None, None


def parse_goae_text(raw_text: str) -> list[GoaeChunk]:
    """
    Zerlegt den Volltext in GoaeChunk-Objekte.
    Nutzt eine einfache Line-Scan-Strategie mit Lookahead: eine neue Ziffer
    beginnt erst, wenn die aktuelle Zeile das Entry-Pattern erfüllt UND im
    nachfolgenden Block (bis zur nächsten Kandidatenzeile) ein Betrag zu
    finden ist - das filtert False Positives aus reinen Aufzählungen im
    Fließtext heraus.
    """
    lines = raw_text.splitlines()
    chapter = ""
    chunks: list[GoaeChunk] = []

    candidate_idx: list[int] = []
    for i, line in enumerate(lines):
        if _is_boilerplate(line):
            continue
        if _ENTRY_START.match(line):
            candidate_idx.append(i)

    for pos, idx in enumerate(candidate_idx):
        end_idx = candidate_idx[pos + 1] if pos + 1 < len(candidate_idx) else len(lines)
        block_lines = [l for l in lines[idx:end_idx] if not _is_boilerplate(l)]
        block_text = "\n".join(block_lines).strip()
        if not block_text:
            continue

        fee_value, fee_currency = _extract_fee(block_text)
        if fee_value is None:
            # Kein Betrag im Block gefunden -> vermutlich Fließtext-Nummerierung,
            # kein echter Leistungsziffer-Eintrag. Verwerfen.
            continue

        code = _ENTRY_START.match(lines[idx]).group(1)

        # Kapitel-Kontext aus den Zeilen davor ableiten (letzter bekannter Header)
        for back in range(idx, -1, -1):
            ch = _match_chapter(lines[back])
            if ch:
                chapter = ch
                break

        chunks.append(
            GoaeChunk(
                code=code,
                chapter=chapter,
                raw_text=block_text,
                fee_value=fee_value,
                fee_currency=fee_currency,
                start_line=idx,
                end_line=end_idx,
            )
        )

    return chunks


_GENERAL_PROVISIONS_HEADER = re.compile(r"^\f?([A-Z])\s*-\s*.+?\|\s*Allgemeine Bestimmungen\s*$")
_ANY_CHAPTER_HEADER = re.compile(r"^\f?[A-Z]\s*-\s*.+\|.+$")
_STANDALONE_ALLG_SUBHEADING = re.compile(r"^Allgemeine Bestimmungen\s*$")


def parse_general_provisions(raw_text: str) -> list[GoaeChunk]:
    """
    Extrahiert die kapitelweiten "Allgemeine Bestimmungen"-Abschnitte der NEUEN GoÄ
    (Referentenentwurf). Diese Abschnitte haben ein sauberes, wiederkehrendes
    Header-Muster "<Buchstabe> - <Kapiteltitel> | Allgemeine Bestimmungen", das als
    Seiten-Kopfzeile auf jeder Seite des Abschnitts wiederholt wird - im Unterschied
    zur ALTEN GoÄ, wo "Allgemeine Bestimmungen" auf uneinheitlichen Gliederungsebenen
    (Kapitel bis Unter-Unterebene) ohne verlaessliches Abgrenzungsmuster auftaucht.
    Deshalb NUR fuer die neue GoÄ gedacht - die alte GoÄ bleibt bei der manuell
    verifizierten Kuration in goae_general_provisions_delta.json.

    Strategie: alle Kapitel-Header-Zeilen sammeln, aufeinanderfolgende IDENTISCHE
    Header (Seiten-Wiederholung) zu einer logischen Grenze zusammenfassen; ein
    Abschnitt beginnt an einer "... | Allgemeine Bestimmungen"-Grenze und endet an
    der naechsten Grenze mit abweichendem Header-Text (naechstes Kapitel oder
    naechster regulaerer Unterabschnitt). Wiederholte Seiten-Header und die
    redundante "Allgemeine Bestimmungen"-Zwischenueberschrift werden aus dem
    Fliesstext entfernt.
    """
    lines = raw_text.splitlines()

    boundary: list[tuple[int, str, bool]] = []
    for i, line in enumerate(lines):
        stripped = line.strip("\f")
        if _GENERAL_PROVISIONS_HEADER.match(stripped):
            boundary.append((i, stripped, True))
        elif _ANY_CHAPTER_HEADER.match(stripped):
            boundary.append((i, stripped, False))

    collapsed: list[tuple[int, str, bool]] = []
    for idx, text, is_allg in boundary:
        if collapsed and collapsed[-1][1] == text:
            continue
        collapsed.append((idx, text, is_allg))

    chunks: list[GoaeChunk] = []
    for pos, (idx, text, is_allg) in enumerate(collapsed):
        if not is_allg:
            continue
        end_idx = collapsed[pos + 1][0] if pos + 1 < len(collapsed) else len(lines)
        letter = text[0]

        body_lines = []
        for l in lines[idx + 1:end_idx]:
            s = l.strip("\f")
            if _is_boilerplate(s) or _GENERAL_PROVISIONS_HEADER.match(s) or _STANDALONE_ALLG_SUBHEADING.match(s):
                continue
            body_lines.append(l)

        body_text = "\n".join(body_lines).strip()
        if not body_text:
            continue

        chunks.append(
            GoaeChunk(
                code=f"ALLG_{letter}",
                chapter=text,
                raw_text=body_text,
                fee_value=None,
                fee_currency=None,
                start_line=idx,
                end_line=end_idx,
            )
        )

    return chunks


def qa_report(chunks: list[GoaeChunk]) -> dict:
    """Einfache Plausibilitäts-Prüfung für die manuelle Stichprobenkontrolle."""
    codes_numeric = []
    duplicates = []
    seen = set()
    for c in chunks:
        if c.code in seen:
            duplicates.append(c.code)
        seen.add(c.code)
        m = re.match(r"^(\d+)", c.code)
        if m:
            codes_numeric.append(int(m.group(1)))

    codes_numeric.sort()
    gaps = []
    for a, b in zip(codes_numeric, codes_numeric[1:]):
        if b - a > 1 and b - a <= 20:  # grobe Heuristik, große Sprünge sind normal (Kapitelwechsel)
            gaps.append((a, b))

    return {
        "total_chunks": len(chunks),
        "unique_codes": len(seen),
        "duplicate_codes": duplicates,
        "min_code": min(codes_numeric) if codes_numeric else None,
        "max_code": max(codes_numeric) if codes_numeric else None,
        "suspicious_small_gaps": gaps[:30],  # nur die ersten 30 zur Sichtprüfung
    }
