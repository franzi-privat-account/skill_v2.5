"""
avb_coverage_check.py
----------------------
Deterministischer Recall-/Faktentreue-Check fuer die AVB-Update-Pipeline.

Wichtige Abgrenzung: dies ist NICHT der semantische Teil (versteht die Klausel
die GoÄ-Reform inhaltlich richtig?) - das kann nur gemessen werden (siehe
golden_test_set.json), nicht deterministisch bewiesen. Was HIER geprueft wird,
ist zu 100% beweisbar, ohne LLM-Urteil:
1. Wurde jede im AVB-Text EXPLIZIT genannte "Ziffer N" von der Pipeline
   ueberhaupt irgendwo adressiert (related_goae_codes)? -> Recall-Floor.
2. Behauptet ein Update etwas UEBER eine Ziffer, das der DB widerspricht
   (z.B. "unveraendert", obwohl sie laut compare_versions() gestrichen oder
   geaendert ist), oder referenziert es eine Ziffer, die in KEINER der beiden
   GoÄ-Versionen existiert (Tippfehler/Halluzination)? -> Faktentreue-Check.
"""

import re
from dataclasses import dataclass, field

from goae.core.db import compare_versions, get_chunk

# Gleiches Muster wie in avb_updater.analyze_avb_programmatic, hier zusaetzlich
# mit Ausschluss von GOZ-Referenzen (Zahnaerzte-Gebuehrenordnung, NICHT GoÄ) -
# "Ziffer 1040 GOZ" darf nicht als GoÄ-Ziffer gezaehlt werden.
_CODE_MENTION = re.compile(r"\bZiffer\s+(\d{1,4}[a-z]?)\b", re.IGNORECASE)
_GOZ_TAIL = re.compile(r"\s*(?:der\s+)?\(?GOZ\b", re.IGNORECASE)
_GOZ_EXCLUDE_WINDOW = 15


@dataclass
class CoverageReport:
    mentioned_codes: set
    addressed_codes: set
    missed_codes: set
    factual_errors: list = field(default_factory=list)
    coverage_ratio: float = 1.0


def extract_mentioned_codes(avb_text: str) -> set[str]:
    """Findet alle explizit im Text genannten GoÄ-Ziffern. Schliesst Ziffern
    aus, die im selben Atemzug als GOZ (Zahnaerzte, anderer Gebuehrenrahmen)
    bezeichnet werden - sonst falsch-positiver 'missed code' Alarm."""
    codes = set()
    for m in _CODE_MENTION.finditer(avb_text):
        tail = avb_text[m.end():m.end() + _GOZ_EXCLUDE_WINDOW]
        if _GOZ_TAIL.match(tail):
            continue
        codes.add(m.group(1))
    return codes


def check_coverage(avb_text: str, updates: list[dict], version_old: str, version_new: str) -> CoverageReport:
    """Kreuzt die im Text genannten Ziffern mit dem, was die Pipeline tatsaechlich
    adressiert hat, und prueft behauptete Fakten gegen goae_db.compare_versions().
    `updates` ist die rohe Update-Liste (Dicts), wie sie analyze_avb_agentic() /
    analyze_avb_programmatic() zurueckgeben - dieselbe Form, die in
    st.session_state["avb_results"][i]["updates"] liegt."""
    mentioned = extract_mentioned_codes(avb_text)
    addressed: set = set()
    for u in updates:
        addressed.update(u.get("related_goae_codes", []))

    missed = mentioned - addressed

    comparison = compare_versions(version_old, version_new)
    removed_codes = set(comparison["removed"])
    changed_codes = {c["code"] for c in comparison["changed"]}

    factual_errors: list[str] = []
    for u in updates:
        codes = u.get("related_goae_codes", [])
        reasoning_lower = (u.get("reasoning") or "").lower()
        for code in codes:
            old_chunk = get_chunk(version_old, code)
            new_chunk = get_chunk(version_new, code)
            if old_chunk is None and new_chunk is None:
                factual_errors.append(
                    f"Ziffer {code}: existiert in keiner der beiden GoÄ-Versionen - vermutlich Tippfehler/Halluzination."
                )
                continue
            if "unveränder" in reasoning_lower or "unveraendert" in reasoning_lower:
                if code in removed_codes:
                    factual_errors.append(
                        f"Ziffer {code}: als 'unverändert' bezeichnet, ist aber in der neuen GoÄ gestrichen."
                    )
                elif code in changed_codes:
                    factual_errors.append(
                        f"Ziffer {code}: als 'unverändert' bezeichnet, hat sich laut DB aber geändert."
                    )

    coverage_ratio = (len(mentioned) - len(missed)) / len(mentioned) if mentioned else 1.0

    return CoverageReport(
        mentioned_codes=mentioned,
        addressed_codes=addressed,
        missed_codes=missed,
        factual_errors=factual_errors,
        coverage_ratio=coverage_ratio,
    )
