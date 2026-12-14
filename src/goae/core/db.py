"""
goae_db.py
----------
SQLite-Layer für die GoÄ-Chunks. Bewusst KEINE Vektor-DB:
Der Zugriff ist im Regelfall ein exakter Code-Lookup (deterministisch,
auditierbar). Für Fälle, in denen der Code nicht bekannt ist ("welche
Ziffer deckt Leistung X ab"), steht zusätzlich eine SQLite FTS5-Volltext-
suche zur Verfügung - kein separates Vector-DB-System nötig.
"""

import re
import sqlite3
from typing import Optional

from goae.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS goae_chunks (
    version      TEXT NOT NULL,
    code         TEXT NOT NULL,
    chapter      TEXT,
    raw_text     TEXT NOT NULL,
    fee_value    REAL,
    fee_currency TEXT,
    source_file  TEXT,
    ingested_at  TEXT,
    PRIMARY KEY (version, code)
);

CREATE TABLE IF NOT EXISTS goae_chunks_review (
    version      TEXT NOT NULL,
    code         TEXT NOT NULL,
    raw_text     TEXT NOT NULL,
    reason       TEXT,
    resolved     INTEGER DEFAULT 0
);

CREATE VIRTUAL TABLE IF NOT EXISTS goae_fts USING fts5(
    version, code, raw_text
);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def list_versions() -> list[str]:
    with get_connection() as conn:
        rows = conn.execute("SELECT DISTINCT version FROM goae_chunks ORDER BY version").fetchall()
        return [r["version"] for r in rows]


def get_chunk(version: str, code: str) -> Optional[sqlite3.Row]:
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM goae_chunks WHERE version = ? AND code = ?",
            (version, code),
        ).fetchone()


def list_codes(version: str) -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT code FROM goae_chunks WHERE version = ? ORDER BY CAST(code AS INTEGER)",
            (version,),
        ).fetchall()
        return [r["code"] for r in rows]


def list_codes_by_chapter(version: str, chapter: str, exclude_code: Optional[str] = None, limit: int = 8) -> list[sqlite3.Row]:
    """Liefert Nachbar-Ziffern im selben Kapitel - fuer die Jump-to-Source-Ansicht
    (zeigt die strukturelle Umgebung einer Fundstelle, nicht nur den isolierten
    Chunk)."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT code, chapter FROM goae_chunks
            WHERE version = ? AND chapter = ? AND code != ?
            ORDER BY CAST(code AS INTEGER)
            LIMIT ?
            """,
            (version, chapter, exclude_code or "", limit),
        ).fetchall()


def _fts5_safe_query(query: str) -> str:
    """Baut aus einer rohen Freitext-Eingabe eine FTS5-sichere MATCH-Query.
    Rohe Eingaben (getippt im UI ODER von Claude generiert, siehe avb_updater.py
    assemble_dynamic_context) koennen FTS5-Sonderzeichen enthalten (z.B. '.', '-',
    ':'), die sonst zu 'fts5: syntax error' fuehren. Jedes Wort wird einzeln in
    doppelte Anfuehrungszeichen gesetzt (Phrase-Escaping pro Token), die Woerter
    bleiben weiterhin implizit UND-verknuepft (Standard-FTS5-Verhalten)."""
    words = re.findall(r"\w+", query, flags=re.UNICODE)
    if not words:
        return '""'
    return " ".join(f'"{w}"' for w in words)


def search_fulltext(version: str, query: str, limit: int = 15) -> list[sqlite3.Row]:
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT c.code, c.chapter, c.fee_value, c.fee_currency,
                   snippet(goae_fts, 2, '[', ']', ' … ', 12) AS snippet
            FROM goae_fts
            JOIN goae_chunks c ON c.version = goae_fts.version AND c.code = goae_fts.code
            WHERE goae_fts.version = ? AND goae_fts MATCH ?
            LIMIT ?
            """,
            (version, _fts5_safe_query(query), limit),
        ).fetchall()


def get_review_items(version: Optional[str] = None) -> list[sqlite3.Row]:
    with get_connection() as conn:
        if version:
            return conn.execute(
                "SELECT * FROM goae_chunks_review WHERE version = ? AND resolved = 0", (version,)
            ).fetchall()
        return conn.execute("SELECT * FROM goae_chunks_review WHERE resolved = 0").fetchall()


def _normalize(text: str) -> str:
    """Whitespace-Normalisierung für den Textvergleich (Layout-Whitespace aus
    pdftotext -layout ist nicht inhaltlich relevant und soll keine false positives
    als 'geändert' erzeugen)."""
    return " ".join(text.split())


def compare_versions(version_old: str, version_new: str) -> dict:
    """
    Berechnet die Gesamtübersicht zweier Versionen:
    - removed: Ziffern nur in version_old (gestrichen / umnummeriert)
    - added: Ziffern nur in version_new (neu eingeführt)
    - changed: Ziffern in beiden, aber Text und/oder Gebühr unterschiedlich
    - unchanged_count: Ziffern in beiden, textlich und in der Gebühr identisch

    Reine Python-Set-Operationen auf zwei bereits geladenen Code-Mengen -
    bei ~1000-2000 Ziffern pro Version völlig unkritisch in der Laufzeit,
    kein Grund für aufwendigere DB-seitige Diff-Logik.
    """
    with get_connection() as conn:
        old_rows = {
            r["code"]: r
            for r in conn.execute(
                "SELECT code, raw_text, fee_value, fee_currency FROM goae_chunks WHERE version = ?",
                (version_old,),
            ).fetchall()
        }
        new_rows = {
            r["code"]: r
            for r in conn.execute(
                "SELECT code, raw_text, fee_value, fee_currency FROM goae_chunks WHERE version = ?",
                (version_new,),
            ).fetchall()
        }

    old_codes = set(old_rows.keys())
    new_codes = set(new_rows.keys())

    removed = sorted(old_codes - new_codes, key=lambda c: (len(c), c))
    added = sorted(new_codes - old_codes, key=lambda c: (len(c), c))
    common = old_codes & new_codes

    # Alter Regelhoechstsatz (siehe goae_general_provisions_delta.json, § 5 alt):
    # die tatsaechlich abgerechnete Alt-Gebuehr lag i.d.R. beim 2,3-fachen des
    # Gebuehrensatzes. Die neue GoÄ kennt diesen Faktor nicht mehr (fixer Betrag,
    # siehe § 4/§ 5 neu) - ein Vergleich alter_Satz*2,3 vs. neuer_Satz gibt ein
    # deterministisches (nicht geratenes) Signal, welche Ziffern wirtschaftlich
    # besonders stark verschoben wurden, OHNE eine nicht existierende Umnummerierungs-
    # Zuordnung zu unterstellen.
    OLD_REGELHOECHSTSATZ = 2.3
    NOTABLE_SHIFT_THRESHOLD = 0.3  # Abweichung > 30% vom Faktor 1,0 gilt als auffaellig

    changed = []
    unchanged_count = 0
    for code in common:
        o, n = old_rows[code], new_rows[code]
        text_changed = _normalize(o["raw_text"]) != _normalize(n["raw_text"])
        fee_changed = o["fee_value"] != n["fee_value"]
        if text_changed or fee_changed:
            implied_factor_shift = None
            notable_shift = False
            if o["fee_value"] and n["fee_value"]:
                implied_factor_shift = round(n["fee_value"] / (o["fee_value"] * OLD_REGELHOECHSTSATZ), 2)
                notable_shift = abs(implied_factor_shift - 1.0) > NOTABLE_SHIFT_THRESHOLD
            changed.append(
                {
                    "code": code,
                    "old_fee": o["fee_value"],
                    "new_fee": n["fee_value"],
                    "fee_changed": fee_changed,
                    "text_changed": text_changed,
                    "implied_factor_shift": implied_factor_shift,
                    "notable_shift": notable_shift,
                }
            )
        else:
            unchanged_count += 1

    changed.sort(key=lambda c: (len(c["code"]), c["code"]))

    return {
        "removed": removed,
        "added": added,
        "changed": changed,
        "unchanged_count": unchanged_count,
        "total_old": len(old_codes),
        "total_new": len(new_codes),
    }


def update_chunk(version: str, code: str, new_text: str) -> None:
    """Überschreibt raw_text für (version, code) in goae_chunks und hält goae_fts synchron.
    FTS5 kennt kein UPDATE — daher delete + insert für den FTS-Eintrag."""
    con = get_connection()
    con.execute(
        "UPDATE goae_chunks SET raw_text = ? WHERE version = ? AND code = ?",
        (new_text, version, code),
    )
    con.execute(
        "DELETE FROM goae_fts WHERE version = ? AND code = ?",
        (version, code),
    )
    con.execute(
        "INSERT INTO goae_fts(version, code, raw_text) VALUES (?, ?, ?)",
        (version, code, new_text),
    )
    con.commit()
