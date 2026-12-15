"""
avb_updater.py
---------------
Dritter Baustein des GoÄ Intelligence Layer: liest ein hochgeladenes AVB-Dokument
(Allgemeine Versicherungsbedingungen) komplett durch und laesst Claude vorschlagen,
welche Klauseln im Licht der GoÄ-Reform ueberarbeitet werden sollten.

Architekturprinzip (wie im Rest des Projekts): Claude schlaegt vor, Code prueft nach.
1. Claude bekommt den vollen AVB-Text + eine komprimierte Zusammenfassung der
   Go�-Reform (aus goae_db.compare_versions) und liefert ueber erzwungenen Tool Use
   eine Liste konkreter Aenderungsvorschlaege.
2. validate_avb_updates() prueft JEDEN Vorschlag deterministisch, BEVOR er dem
   Menschen angezeigt wird: existiert das Original-Zitat wortwoertlich im Dokument?
   ist der Vorschlag nicht leer oder identisch mit dem Original? Nur validierte
   Vorschlaege duerfen uebernommen werden - das ist der "Quality Check".
3. Der Mensch sieht die GESAMTE Liste auf einmal (bewusst kein Einzel-Review) und
   gibt sie en bloc frei oder verwirft einzelne Punkte manuell.
4. apply_updates() wendet nur die vom Menschen freigegebenen Aenderungen an.
5. apply_updates_docx_inplace() bearbeitet das Original-.docx stiltreu (markierte Fassung
   mit Begruendung als Word-Kommentar je Textstelle); build_change_protocol_docx() erzeugt
   das Aenderungsprotokoll (Begruendung, GoÄ-Bezug, Kundenvorgaben, Luecken). (Nur .docx:
   PDF-Upload/-Export wurden entfernt, da Word sich zuverlaessiger UND stiltreu bearbeiten laesst.)
6. Optionale Kundenvorgaben (avb_requirements.py) gehen als verbindlicher Block an den
   Updater; Anwendung und Luecken werden pro Vorgaben-ID ausgewiesen und gegengeprueft.

Wichtig: Dies ersetzt keine juristische Pruefung. Das Ergebnis ist ein Entwurf fuer
die Fachabteilung (Recht/Produkt), keine freigegebene Vertragsaenderung.
"""

import os
import re
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from goae.avb.avb_coverage_check import _GOZ_TAIL, _GOZ_EXCLUDE_WINDOW
from goae.core import llm_logger
from goae.core.db import get_chunk, search_fulltext

from goae.config import GENERAL_PROVISIONS_PATH

PRICING_PER_MTOK = llm_logger.PRICING_PER_MTOK


def estimate_cost_usd(usage: dict, model: str | None = None) -> float:
    return llm_logger.estimate_cost_usd(usage, model or llm_logger.current_model())

TOOL_SCHEMA = {
    "name": "propose_avb_updates",
    # strict: die API garantiert schemakonforme Struktur (Sonnet 4.6 lieferte sonst die Liste als
    # JSON-Text mit kaputten Anführungszeichen, z.B. „Höchstsätze").
    "strict": True,
    "description": (
        "Returns a list of clauses in the AVB document that should be reviewed or "
        "updated in light of the GOÄ reform, each with a concrete rewording proposal."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "updates": {
                "type": "array",
                "description": (
                    "Every clause that references GOÄ, medical fee multipliers, or fee "
                    "reimbursement mechanics and may need review. If a clause already "
                    "references the GOÄ dynamically (e.g. 'in der jeweils geltenden "
                    "Fassung') and needs no textual change, do not include it."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "clause_reference": {
                            "type": "string",
                            "description": "Short human label, e.g. '§ 5 Abs. 2' or 'Abschnitt zu Erstattungshöchstsätzen'.",
                        },
                        "document_section": {
                            "type": "string",
                            "description": (
                                "The exact numbered section heading this excerpt appears under in the "
                                "document TEXT PROVIDED, copied exactly as printed there (e.g. '2.1', "
                                "'4.1', '3.2'). REQUIRED and CRITICAL: many AVB documents repeat the "
                                "identical boilerplate sentence under several different tariff sections "
                                "(e.g. the same 'Höchstsätze der GOÄ' sentence appears under both 2.1 "
                                "and 4.1). This field is the ONLY reliable way to tell those apart when "
                                "applying the change to the correct location - get it exactly right, "
                                "matching the nearest preceding numbered heading like '2.1' or '4.1'."
                            ),
                        },
                        "original_excerpt": {
                            "type": "string",
                            "description": "The exact original wording, copied verbatim from the document text provided.",
                        },
                        "proposed_text": {
                            "type": "string",
                            "description": "The suggested replacement wording.",
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Why this clause is affected by the GOÄ reform, in one or two sentences.",
                        },
                        "related_goae_codes": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "GOÄ Ziffern this clause relates to, if identifiable. Empty array if none.",
                        },
                        "related_general_provisions": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "If this clause is justified by a GENERAL provision (not a specific "
                                "GOÄ Ziffer), list the exact matching topic string(s) from this fixed "
                                "set: 'Gebührensatz-Berechnung', 'Abweichende Vereinbarung / "
                                "Steigerungsfaktor', 'Begründungs- und Informationspflicht bei "
                                "Faktor-Erhöhung'. Use these exact strings, no paraphrasing. Empty "
                                "array if not applicable."
                            ),
                        },
                        "applied_requirements": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "IDs of the customer requirements (e.g. 'VG-03') that governed this "
                                "rewording. Only IDs from the provided list. Empty array if no "
                                "customer requirements were provided or none applies to this clause."
                            ),
                        },
                        "requirement_note": {
                            "type": "string",
                            "description": (
                                "One sentence (German) on HOW the customer requirements were applied, "
                                "e.g. 'Musterformulierung VG-03 wörtlich übernommen, Terminologie nach "
                                "VG-02'. Empty string if no requirement applies."
                            ),
                        },
                    },
                    "required": [
                        "clause_reference",
                        "document_section",
                        "original_excerpt",
                        "proposed_text",
                        "reasoning",
                        "related_goae_codes",
                        "related_general_provisions",
                        "applied_requirements",
                        "requirement_note",
                    ],
                    "additionalProperties": False,
                },
            },
            "requirement_gaps": {
                "type": "array",
                "description": (
                    "Gaps in the customer requirements: GOÄ-affected clauses or reform topics for "
                    "which the provided requirements give no (sufficient) guidance. Empty array if "
                    "no customer requirements were provided."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "gap_topic": {"type": "string", "description": "Short German topic label."},
                        "document_section": {
                            "type": "string",
                            "description": "Affected numbered section of the AVB (e.g. '4.1'), or '' if document-wide.",
                        },
                        "description": {
                            "type": "string",
                            "description": "German: what is not covered by the requirements and why it matters for the GOÄ reform.",
                        },
                        "suggested_requirement_text": {
                            "type": "string",
                            "description": "German: proposed wording for a NEW requirement that would close the gap.",
                        },
                        "related_general_provisions": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Matching topic strings from the fixed general-provisions set, or empty.",
                        },
                    },
                    "required": [
                        "gap_topic",
                        "document_section",
                        "description",
                        "suggested_requirement_text",
                        "related_general_provisions",
                    ],
                    "additionalProperties": False,
                },
            },
            "requirement_assessment": {
                "type": "array",
                "description": (
                    "One entry per provided customer requirement ID. Empty array if no customer "
                    "requirements were provided."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "requirement_id": {"type": "string"},
                        "status": {
                            "type": "string",
                            "enum": ["angewendet", "nicht_einschlaegig", "widerspruch_zur_neuen_goae"],
                        },
                        "comment": {"type": "string", "description": "German, one sentence."},
                    },
                    "required": ["requirement_id", "status", "comment"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["updates", "requirement_gaps", "requirement_assessment"],
        "additionalProperties": False,
    },
}

SYSTEM_INSTRUCTIONS = """Du bist ein Assistent fuer die Ueberarbeitung von Versicherungsbedingungen (AVB)
im Licht einer Reform der Gebuehrenordnung fuer Aerzte (GOÄ).

Aufgabe:
1. Lies das vollstaendige AVB-Dokument, das dir als Nutzer-Text uebergeben wird.
2. Identifiziere JEDE Klausel, die sich auf die GOÄ, Steigerungsfaktoren, Hoechstsaetze,
   Regelhoechstsaetze, Bemessungsgrundsaetze, Punktwert/Punktzahl oder die Erstattung
   aerztlicher Gebuehren bezieht - AUCH WENN keine konkrete GOÄ-Ziffer genannt wird. Reale
   AVB-Klauseln formulieren das meist generisch (z.B. "im Rahmen der Hoechstsaetze der
   amtlichen deutschen Gebuehrenordnung fuer Aerzte"), nicht ueber einzelne Ziffern - das
   ist genauso relevant wie eine Klausel mit expliziter Ziffer.
3. Bewerte anhand der mitgelieferten Reform-Zusammenfassung UND der Paragraphen-Zusammen-
   fassung (Gebuehrensatz-Mechanik §5/§4, Faktor-Vereinbarung §2, Begruendungspflicht §12),
   ob die Klausel sprachlich angepasst werden sollte. Wichtig: Klauseln, die bereits
   dynamisch auf die GOÄ verweisen (z.B. "in der jeweils geltenden Fassung") brauchen in
   der Regel KEINE Aenderung - nenne sie nur, wenn ein echtes inhaltliches Problem vorliegt.
4. Fuer jede betroffene Klausel: liefere das Original-Zitat WORTWOERTLICH aus dem
   Dokumenttext (exakte Kopie, keine Paraphrase), einen konkreten Formulierungsvorschlag
   und eine kurze Begruendung.
4b. KRITISCH - 'document_section': trage die naechstgelegene VORAUSGEHENDE nummerierte
   Ueberschrift aus dem Dokumenttext ein (z.B. "2.1", "4.1", "3.2"), exakt wie dort
   gedruckt. Viele AVB-Dokumente wiederholen denselben Boilerplate-Satz woertlich in
   mehreren Tarifabschnitten (z.B. steht "im Rahmen der Hoechstsaetze der amtlichen
   deutschen Gebuehrenordnung fuer Aerzte" identisch unter 2.1 UND 4.1). 'document_section'
   ist die EINZIGE zuverlaessige Information, um bei der spaeteren automatischen
   Anwendung die richtige Fundstelle zu treffen - ohne sie werden Aenderungen im
   falschen Abschnitt eingefuegt. Niemals leer lassen, niemals raten wenn unklar -
   dann lieber die naechstgelegene Ueberschrift oberhalb der Fundstelle nennen.
5. Erfinde keine Klauseln, die nicht im Dokument stehen. Wenn du unsicher bist, ob eine
   Stelle wirklich betroffen ist, lass sie lieber weg, statt zu raten.
6. Nachvollziehbarkeit der Quelle: wenn eine konkrete GOÄ-Ziffer die Klausel begruendet,
   trage sie in 'related_goae_codes' ein. Wenn stattdessen eine ALLGEMEINE Bestimmung
   (Gebuehrensatz-Mechanik, Faktor-Vereinbarung oder Begruendungspflicht) den Ausschlag
   gibt, trage den passenden Topic-String in 'related_general_provisions' ein (exakt aus
   der vorgegebenen Liste, keine eigene Formulierung). Beide Felder koennen leer sein,
   aber fuelle mindestens eines, wenn eine konkrete Begruendung identifizierbar ist.
7. Begruendung ('reasoning'): erklaere in ein bis zwei Saetzen konkret, WELCHE Aenderung der
   GOÄ (alte vs. neue Regel, mit Paragraph bzw. Ziffer) die Anpassung notwendig macht und WAS
   die neue Formulierung dadurch loest. Keine Floskeln - die Begruendung wird woertlich in das
   Aenderungsprotokoll fuer Fachbereich und Rechtsabteilung uebernommen.
8. KUNDENVORGABEN (nur wenn ein Block "VERBINDLICHE KUNDENVORGABEN" mitgeliefert wird):
   a) Die Vorgaben haben Vorrang bei der Formulierung. Vorgegebene Musterformulierungen sind
      WOERTLICH zu uebernehmen (nur grammatisch noetige Anpassungen). Terminologie- und
      Stilvorgaben gelten fuer jeden Vorschlag.
   b) Trage in 'applied_requirements' jede Vorgaben-ID ein, die die Formulierung bestimmt hat,
      und beschreibe in 'requirement_note' kurz, wie sie angewendet wurde. Nur IDs aus der Liste.
   c) 'requirement_assessment': bewerte JEDE Vorgabe genau einmal - 'angewendet' (in mindestens
      einem Vorschlag genutzt), 'nicht_einschlaegig' (fuer dieses Dokument nicht relevant) oder
      'widerspruch_zur_neuen_goae' (die Vorgabe setzt noch die alte GOÄ-Mechanik voraus, z.B.
      Schwellenwerte wie den 2,3-fachen Satz, Hoechstsaetze, Punktwerte, und darf so nicht
      angewendet werden - dann NICHT befolgen und im Kommentar erklaeren).
   d) 'requirement_gaps': benenne jede Luecke in den Vorgaben - eine betroffene Klausel oder ein
      Reform-Thema (siehe Paragraphen-Zusammenfassung), zu dem keine Vorgabe eine ausreichende
      Regel enthaelt (z.B. Vorgabe gilt nur fuer ambulant, Klausel ist stationaer). Formuliere
      jeweils eine neue Vorgabe ('suggested_requirement_text'), die der Kunde in sein Regelwerk
      aufnehmen kann. Fuer die betroffene Klausel trotzdem einen Vorschlag liefern (auf Basis
      der GOÄ-Analyse und analog zu den vorhandenen Vorgaben).
   Ohne Vorgaben-Block: 'applied_requirements' leer, 'requirement_note' leer,
   'requirement_gaps' und 'requirement_assessment' leere Listen.
9. Rufe ausschliesslich das Tool 'propose_avb_updates' auf.

Hinweis: Dein Vorschlag ist ein Entwurf fuer die menschliche Pruefung durch Recht/Produkt,
keine rechtsverbindliche Aenderung."""


@dataclass
class ValidatedUpdate:
    clause_reference: str
    document_section: str
    original_excerpt: str
    proposed_text: str
    reasoning: str
    related_goae_codes: list
    related_general_provisions: list
    found_in_document: bool
    is_noop: bool
    valid: bool
    note: str
    applied_requirements: list = field(default_factory=list)
    requirement_note: str = ""


def build_goae_reform_summary(comparison: dict, max_examples: int = 15) -> str:
    """Komprimiert das compare_versions()-Ergebnis auf eine kurze Zusammenfassung,
    statt alle ~1245 Ziffern als Kontext mitzuschicken (Kosten- und Fokusgruende)."""
    lines = [
        f"Gestrichene Ziffern (nur in der alten Fassung): {len(comparison['removed'])}",
        f"Neu eingefuehrte Ziffern (nur im Entwurf): {len(comparison['added'])}",
        f"Geaenderte Ziffern (Text und/oder Gebuehr unterschiedlich): {len(comparison['changed'])}",
        f"Unveraendert gebliebene Ziffern: {comparison['unchanged_count']}",
        "",
        "Beispiele geaenderter Ziffern (Ziffer: alte Gebuehr -> neue Gebuehr):",
    ]
    for item in comparison["changed"][:max_examples]:
        old_fee = f"{item['old_fee']:.2f}€" if item["old_fee"] is not None else "n/a"
        new_fee = f"{item['new_fee']:.2f}€" if item["new_fee"] is not None else "n/a"
        lines.append(f"  - Ziffer {item['code']}: {old_fee} -> {new_fee}")

    notable = [item for item in comparison["changed"] if item.get("notable_shift")]
    if notable:
        lines.append("")
        lines.append(
            f"Auffaellige wirtschaftliche Verschiebungen ({len(notable)} von {len(comparison['changed'])} "
            "geaenderten Ziffern, berechnet als neue Gebuehr / (alte Gebuehr x altem Regelhoechstsatz 2,3)):"
        )
        for item in notable[:max_examples]:
            lines.append(f"  - Ziffer {item['code']}: Faktor {item['implied_factor_shift']:.2f} (alt x2,3 vs. neu)")

    if comparison["unchanged_count"] == 0 and comparison["changed"]:
        lines.append("")
        lines.append(
            "Hinweis: keine der gemeinsamen Ziffern ist unveraendert geblieben - "
            "die Reform ueberarbeitet praktisch jede fortbestehende Position."
        )
    return "\n".join(lines)


def build_general_provisions_summary(path: Path = GENERAL_PROVISIONS_PATH) -> str:
    """Laedt goae_general_provisions_delta.json und formatiert die verifizierten
    Paragraphen-Deltas (Gebuehrensatz-Mechanik) als Text-Block. Anders als die
    Ziffer-Gebuehren-Beispiele aus build_goae_reform_summary() ist das der Kontext,
    auf den sich reale AVB-Klauseln tatsaechlich beziehen (Hoechstsatz/Bemessungs-
    grundsaetze), nicht einzelne Leistungsziffern."""
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    lines = [
        "Zentrale Aenderungen der Gebuehrensatz-Mechanik (Paragraphenteil, alte vs. neue GOÄ):",
        "",
    ]
    for p in data.get("provisions", []):
        lines.append(f"- {p['topic']} ({p['old_reference']} -> {p['new_reference']})")
        lines.append(f"  Alt: {p['old_rule']}")
        lines.append(f"  Neu: {p['new_rule']}")
        lines.append(f"  Relevanz fuer AVB: {p['relevance_for_avb']}")
        lines.append("")
    return "\n".join(lines).rstrip()


_GENERAL_PROVISIONS_CACHE: dict[Path, dict] = {}


def get_provision_by_topic(topic: str, path: Path = GENERAL_PROVISIONS_PATH) -> Optional[dict]:
    """Sucht einen einzelnen Eintrag aus goae_general_provisions_delta.json anhand
    des exakten 'topic'-Strings - fuer die Quellennachweis-Anzeige im UI. Jede Datei
    wird einmalig geladen und im Prozess pro aufgeloestem Pfad zwischengespeichert
    (relativ und absolut geschrieben = dieselbe Datei; kleine, seltenveraenderte
    Referenzdatei)."""
    key = Path(path).resolve()
    if key not in _GENERAL_PROVISIONS_CACHE:
        with open(path, "r", encoding="utf-8") as fh:
            _GENERAL_PROVISIONS_CACHE[key] = json.load(fh)
    for p in _GENERAL_PROVISIONS_CACHE[key].get("provisions", []):
        if p["topic"] == topic:
            return p
    return None


_COMPONENT_NAMES = {
    "profile_avb_document": "GoÄ Agent 1 (Profiler)",
    "propose_avb_updates": "GoÄ Agent 2 (Updater)",
}

_EFFORT = {
    "profile_avb_document": "low",
    "propose_avb_updates": "medium",
}


def _run_tool_call(
    client, system_blocks: list, user_content: str, tool_schema: dict, tool_name: str
) -> tuple[dict, dict]:
    """Gemeinsamer Low-Level-Call fuer alle erzwungenen Tool-Use-Aufrufe in diesem
    Modul (Profiler UND Updater) - vermeidet doppelten Boilerplate fuer Timing/Kosten-
    Instrumentierung. Gibt (tool_input, usage_dict) zurueck."""
    start = time.perf_counter()
    model = llm_logger.current_model()
    response, block = llm_logger.call_tool(
        client,
        _COMPONENT_NAMES.get(tool_name, tool_name),
        tool=tool_schema,
        system=system_blocks,
        messages=[{"role": "user", "content": user_content}],
        # Thinking zählt in max_tokens mit; bei langen AVBs reichten 16000 nicht (B 130), mit Kunden-
        # vorgaben auch 32000 nicht (ERGO, 2026-11-12). Streaming macht 64000 unkritisch.
        max_tokens=64000,
        model=model,
        # Profiler extrahiert nur Begriffe -> wenig Denken noetig; Updater braucht Urteilsvermoegen,
        # aber nicht die volle Tiefe von 'high' (das sprengte das Budget).
        effort=_EFFORT.get(tool_name),
    )
    elapsed_seconds = time.perf_counter() - start

    if block is None:
        raise RuntimeError(f"Claude hat keinen gueltigen tool_use Block fuer '{tool_name}' zurueckgegeben.")
    tool_input = llm_logger.parse_tool_input(block, tool_schema)
    usage = response.usage
    usage_dict = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
    usage_dict["elapsed_seconds"] = elapsed_seconds
    usage_dict["estimated_cost_usd"] = estimate_cost_usd(usage_dict, model)
    usage_dict["model"] = model
    return tool_input, usage_dict


def _call_updater(avb_text: str, system_blocks: list, api_key: Optional[str] = None) -> dict:
    """Der eigentliche 'Updater'-Call (Agent 2): Claude bekommt den AVB-Text plus
    einen fertig zusammengestellten GoÄ-Kontext (system_blocks) und schlaegt Klausel-
    Aenderungen vor. Wird sowohl vom bisherigen Single-Call-Modus (analyze_avb) als
    auch vom neuen 2-Step-Modus (analyze_avb_agentic) genutzt - nur der Kontext
    unterscheidet sich."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    tool_input, usage_dict = _run_tool_call(
        client, system_blocks, f"AVB-Dokument (vollstaendig):\n\n{avb_text}", TOOL_SCHEMA, "propose_avb_updates"
    )
    return {
        "updates": tool_input.get("updates", []),
        "requirement_gaps": tool_input.get("requirement_gaps", []),
        "requirement_assessment": tool_input.get("requirement_assessment", []),
        "usage": usage_dict,
    }


def _requirements_system_block(requirements_block: Optional[str]) -> list:
    """Kundenvorgaben als eigener, gecachter System-Block - identisch fuer alle Dokumente
    eines Laufs, daher lohnt der Cache-Breakpoint."""
    if not requirements_block:
        return []
    return [{"type": "text", "text": requirements_block, "cache_control": {"type": "ephemeral"}}]


def analyze_avb(
    avb_text: str, goae_reform_summary: str, api_key: Optional[str] = None,
    requirements_block: Optional[str] = None,
) -> dict:
    """Single-Call-Modus (bisheriges Verhalten, bewusst erhalten): Claude bekommt den
    vollen AVB-Text + komprimierter Reform-Zusammenfassung + Paragraphen-Kontext in
    EINEM Call. Siehe analyze_avb_agentic() fuer den 2-Step-Modus (Profiler + Updater),
    der beide Modi live vergleichbar macht (Kosten/Latenz-Anzeige im UI)."""
    system_blocks = [
        {"type": "text", "text": SYSTEM_INSTRUCTIONS},
        {
            "type": "text",
            "text": f"GOÄ-Reform-Zusammenfassung (Ziffern/Gebuehren):\n{goae_reform_summary}",
            "cache_control": {"type": "ephemeral"},
        },
        {
            "type": "text",
            "text": build_general_provisions_summary(),
            "cache_control": {"type": "ephemeral"},
        },
        *_requirements_system_block(requirements_block),
    ]
    return _call_updater(avb_text, system_blocks, api_key)


PROFILER_TOOL_SCHEMA = {
    "name": "profile_avb_document",
    "strict": True,
    "description": (
        "Extracts explicit GOÄ Ziffern and general GOÄ/legal concepts mentioned in the "
        "AVB document, WITHOUT knowledge of the reform - just what is mentioned."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "codes": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Explicit GOÄ Ziffern mentioned in the text, e.g. ['1', '5']. Empty if none.",
            },
            "concepts": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "General GOÄ/legal concepts mentioned even WITHOUT an explicit Ziffer, as short "
                    "German search keywords (1-3 words each), e.g. 'Wegegeld', 'Telemedizin', "
                    "'Höchstsätze', 'Steigerungsfaktor', 'Auslagenersatz', 'Analogabrechnung'. "
                    "Empty if none."
                ),
            },
        },
        "required": ["codes", "concepts"],
        "additionalProperties": False,
    },
}

PROFILER_SYSTEM_INSTRUCTIONS = """Du liest ein AVB-Dokument (Versicherungsbedingungen) OHNE Kenntnis der
GOÄ-Reform. Deine einzige Aufgabe: identifiziere,
1. welche konkreten GOÄ-Ziffern explizit genannt werden (z.B. "Ziffer 5"), und
2. welche allgemeinen GOÄ-/Vergütungs-Konzepte erwaehnt werden, auch OHNE dass eine
   konkrete Ziffer genannt wird (z.B. Hoechstsaetze, Steigerungsfaktor, Wegegeld,
   Telemedizin, Auslagenersatz, Analogabrechnung) - als kurze deutsche Suchbegriffe.

Erfinde nichts, was nicht im Text vorkommt. Rufe ausschliesslich das Tool
'profile_avb_document' auf."""


def profile_avb(avb_text: str, api_key: Optional[str] = None) -> dict:
    """Agent 1 ('Profiler'): billiger erster Call, der NUR den AVB-Text bekommt (kein
    GoÄ-Kontext) und Ziffern + Konzepte extrahiert. Grundlage fuer die anschliessende
    deterministische Dynamic Context Assembly (assemble_dynamic_context)."""
    import anthropic

    client = anthropic.Anthropic(api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"))
    system_blocks = [{"type": "text", "text": PROFILER_SYSTEM_INSTRUCTIONS}]
    tool_input, usage_dict = _run_tool_call(
        client, system_blocks, f"AVB-Dokument (vollstaendig):\n\n{avb_text}",
        PROFILER_TOOL_SCHEMA, "profile_avb_document",
    )
    return {
        "codes": tool_input.get("codes", []),
        "concepts": tool_input.get("concepts", []),
        "usage": usage_dict,
    }


def assemble_dynamic_context(
    codes: list[str], concepts: list[str], version_old: str, version_new: str, max_concept_hits: int = 3
) -> str:
    """Dynamic Context Assembly (Agent 2 Vorbereitung) - rein deterministisch, KEIN
    API-Call. Nutzt die bestehende goae_db-Infrastruktur (exakter Lookup fuer Ziffern,
    FTS5-Volltextsuche fuer Konzepte) statt einer neuen Mapping-Tabelle - fuer die
    Ziffer-Umnummerierung existiert keine offizielle Ueberleitungstabelle in der neuen
    GoÄ (geprueft), ein hartes Mapping waere hier ohnehin nicht befuellbar."""
    lines: list[str] = []

    if codes:
        lines.append("Ziffer-genaue Alt/Neu-Gegenueberstellung fuer die im Dokument erwaehnten Ziffern:")
        for code in codes:
            old_chunk = get_chunk(version_old, code)
            new_chunk = get_chunk(version_new, code)
            old_desc = old_chunk["raw_text"] if old_chunk else "nicht in Basisversion vorhanden."
            new_desc = new_chunk["raw_text"] if new_chunk else "nicht in Reformversion vorhanden (evtl. gestrichen oder umnummeriert - keine offizielle Ueberleitungstabelle verfuegbar)."
            lines.append(f"- Ziffer {code}:")
            lines.append(f"    Alt: {old_desc}")
            lines.append(f"    Neu: {new_desc}")
        lines.append("")

    if concepts:
        lines.append("Themenbezogene Fundstellen (Volltextsuche in der neuen GOÄ) fuer erwaehnte Konzepte:")
        for concept in concepts:
            hits = search_fulltext(version_new, concept, limit=max_concept_hits)
            if not hits:
                continue
            lines.append(f"- Konzept '{concept}':")
            for h in hits:
                lines.append(f"    Ziffer {h['code']}: {h['snippet']}")
        lines.append("")

    if not lines:
        lines.append(
            "Keine spezifischen Ziffern oder Konzepte identifiziert - allgemeine Pruefung "
            "auf Basis der Paragraphen-Zusammenfassung."
        )
    return "\n".join(lines).rstrip()


def analyze_avb_agentic(
    avb_text: str,
    version_old: str,
    version_new: str,
    api_key: Optional[str] = None,
    on_profiler_done: Optional[callable] = None,
    requirements_block: Optional[str] = None,
) -> dict:
    """2-Step Agentic Pipeline: Agent 1 (profile_avb) extrahiert Ziffern/Konzepte aus
    dem AVB-Text alleine: Python baut daraus per assemble_dynamic_context() einen
    gezielten Mini-Kontext (statt des generischen, gecappten Reform-Summarys); Agent 2
    (_call_updater) bekommt nur diesen. Liefert zusaetzlich zur bestehenden usage/
    Kosten-Anzeige eine Aufschluesselung profiler_usage/updater_usage, damit sich
    Single-Call- und 2-Step-Modus live im UI vergleichen lassen.

    on_profiler_done: optionaler Callback, wird nach Agent 1 (vor Agent 2) aufgerufen -
    fuer Fortschrittsanzeige im UI (app.py), ohne dass diese Funktion selbst etwas
    ueber Streamlit wissen muss.

    requirements_block: optionale Kundenvorgaben (avb_requirements.format_requirements_block),
    gehen nur an Agent 2 - der Profiler extrahiert weiterhin nur, was im AVB steht."""
    profiler_result = profile_avb(avb_text, api_key=api_key)
    codes = profiler_result["codes"]
    concepts = profiler_result["concepts"]

    if on_profiler_done is not None:
        on_profiler_done(codes, concepts)

    dynamic_context = assemble_dynamic_context(codes, concepts, version_old, version_new)
    llm_logger.log_event("GoÄ Kontext-Zusammenstellung (deterministisch)", "dynamic_context", {
        "codes": codes, "concepts": concepts, "version_old": version_old,
        "version_new": version_new, "context": dynamic_context,
    })

    system_blocks = [
        {"type": "text", "text": SYSTEM_INSTRUCTIONS},
        {
            "type": "text",
            "text": build_general_provisions_summary(),
            "cache_control": {"type": "ephemeral"},
        },
        *_requirements_system_block(requirements_block),
        {"type": "text", "text": f"Gezielter GoÄ-Kontext (aus Profiler-Schritt zusammengestellt):\n{dynamic_context}"},
    ]
    updater_result = _call_updater(avb_text, system_blocks, api_key=api_key)

    profiler_usage = profiler_result["usage"]
    updater_usage = updater_result["usage"]
    combined_usage = {
        "input_tokens": profiler_usage.get("input_tokens", 0) + updater_usage.get("input_tokens", 0),
        "output_tokens": profiler_usage.get("output_tokens", 0) + updater_usage.get("output_tokens", 0),
        "cache_creation_input_tokens": profiler_usage.get("cache_creation_input_tokens", 0) + updater_usage.get("cache_creation_input_tokens", 0),
        "cache_read_input_tokens": profiler_usage.get("cache_read_input_tokens", 0) + updater_usage.get("cache_read_input_tokens", 0),
        "elapsed_seconds": profiler_usage.get("elapsed_seconds", 0) + updater_usage.get("elapsed_seconds", 0),
        "estimated_cost_usd": profiler_usage.get("estimated_cost_usd", 0) + updater_usage.get("estimated_cost_usd", 0),
    }

    return {
        "updates": updater_result["updates"],
        "requirement_gaps": updater_result["requirement_gaps"],
        "requirement_assessment": updater_result["requirement_assessment"],
        "usage": combined_usage,
        "profiler_usage": profiler_usage,
        "updater_usage": updater_usage,
        "profiled_codes": codes,
        "profiled_concepts": concepts,
    }


def validate_avb_updates(avb_text: str, raw_updates: list) -> list[ValidatedUpdate]:
    """Deterministischer Quality Check, VOR der menschlichen Freigabe.
    Nur Vorschlaege mit valid=True duerfen im UI als 'freigebbar' erscheinen."""
    validated = []
    for u in raw_updates:
        original = u.get("original_excerpt", "")
        proposed = u.get("proposed_text", "")

        found = original.strip() != "" and original in avb_text
        is_noop = original.strip() == proposed.strip()

        valid = found and not is_noop and proposed.strip() != ""
        if not found:
            note = "Original-Zitat nicht wortwoertlich im Dokument gefunden - wird NICHT automatisch angewendet."
        elif is_noop:
            note = "Vorschlag ist identisch mit dem Original - kein echter Aenderungsbedarf."
        elif proposed.strip() == "":
            note = "Leerer Vorschlag."
        else:
            note = ""

        validated.append(
            ValidatedUpdate(
                clause_reference=u.get("clause_reference", ""),
                document_section=str(u.get("document_section", "")).strip(),
                original_excerpt=original,
                proposed_text=proposed,
                reasoning=u.get("reasoning", ""),
                related_goae_codes=u.get("related_goae_codes", []),
                related_general_provisions=u.get("related_general_provisions", []),
                found_in_document=found,
                is_noop=is_noop,
                valid=valid,
                note=note,
                applied_requirements=[str(x).strip() for x in (u.get("applied_requirements") or [])],
                requirement_note=u.get("requirement_note", "") or "",
            )
        )
    return validated


def apply_updates(avb_text: str, approved_updates: list[ValidatedUpdate]) -> str:
    """Wendet nur die vom Menschen freigegebenen, deterministisch validierten
    Updates an. Jedes Vorkommen des Original-Zitats wird ersetzt - reale AVBs
    wiederholen dieselbe Boilerplate-Klausel oft in mehreren Tarifabschnitten
    (empirisch festgestellt: eine Klausel kam in einem echten AVB-Dokument 3x vor);
    nur die erste Fundstelle zu ersetzen wuerde nicht-konforme Duplikate stehen
    lassen."""
    result = avb_text
    for u in approved_updates:
        if u.valid:
            result = result.replace(u.original_excerpt, u.proposed_text)
    return result


def goae_basis_labels(u) -> list[str]:
    """Menschenlesbare GoÄ-Quellen einer Aenderung: Ziffern + Paragraph alt -> neu (aus der
    verifizierten Referenzdatei, nicht aus dem LLM-Text). Fuer UI, Word-Kommentar und Protokoll."""
    labels = [f"GOÄ-Ziffer {c}" for c in (getattr(u, "related_goae_codes", None) or [])]
    for topic in getattr(u, "related_general_provisions", None) or []:
        prov = get_provision_by_topic(topic)
        if prov:
            labels.append(f"{topic}: {prov['old_reference']} → {prov['new_reference']}")
        else:
            labels.append(topic)
    return labels


def build_change_comment(u) -> str:
    """Text fuer den Word-Kommentar an einer geaenderten Textstelle."""
    parts = [f"Begründung: {u.reasoning}"]
    basis = goae_basis_labels(u)
    if basis:
        parts.append("GoÄ-Bezug: " + "; ".join(basis))
    if getattr(u, "applied_requirements", None):
        req = "Vorgabe(n): " + ", ".join(u.applied_requirements)
        if getattr(u, "requirement_note", ""):
            req += f" – {u.requirement_note}"
        parts.append(req)
    return "\n".join(parts)


def build_change_protocol_docx(
    doc_name: str,
    applied_updates: list[ValidatedUpdate],
    original_proposals: list[str],
    meta: dict,
    requirement_checks: Optional[list] = None,
    requirement_gaps: Optional[list] = None,
) -> bytes:
    """Aenderungsprotokoll (.docx) mit Begruendung je Textstelle - das in der Sales-Praesi
    versprochene Output-Artefakt neben dem Dokument im Originallayout.

    applied_updates: die freigegebenen Updates in der finalen (ggf. HITL-angepassten) Fassung.
    original_proposals: urspruengliche KI-Vorschlaege, positionsgleich zu applied_updates - so
        werden Anpassungen durch den Fachbereich nachvollziehbar ausgewiesen.
    meta: {"goae_old", "goae_new", "model", "requirements_sources"}.
    requirement_checks: Ergebnis von avb_requirements.check_requirement_refs()["checks"].
    requirement_gaps: rohe Gap-Liste aus dem Updater."""
    import io
    from datetime import date
    from docx import Document
    from docx.enum.section import WD_ORIENT
    from docx.shared import Pt, Cm, RGBColor

    from goae.avb.avb_requirements import STATUS_LABELS

    requirement_checks = requirement_checks or []
    requirement_gaps = requirement_gaps or []
    has_requirements = bool(requirement_checks)

    doc = Document()
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(1.8))
    doc.styles["Normal"].font.size = Pt(10)

    def _italic(text: str):
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.italic = True
        r.font.color.rgb = RGBColor(0x59, 0x59, 0x59)
        return p

    def _kv_table(rows: list[tuple[str, str]]):
        t = doc.add_table(rows=0, cols=2)
        t.style = "Table Grid"
        for k, v in rows:
            cells = t.add_row().cells
            cells[0].width, cells[1].width = Cm(4.5), Cm(21)
            cells[0].paragraphs[0].add_run(k).bold = True
            cells[1].paragraphs[0].add_run(v)
        return t

    def _adjusted(i: int, u) -> bool:
        orig = original_proposals[i] if i < len(original_proposals) else u.proposed_text
        return orig.strip() != u.proposed_text.strip()

    n_adjusted = sum(1 for i, u in enumerate(applied_updates) if _adjusted(i, u))

    doc.add_heading("Änderungsprotokoll – AVB-Anpassung an die neue GOÄ", level=0)
    _italic(
        "Automatisiert erzeugter Entwurf (GoÄ Intelligence Layer). Keine rechtsverbindliche Fassung – "
        "jede Änderung ist durch Fachbereich und Rechtsabteilung zu prüfen und freizugeben."
    )

    doc.add_heading("Zusammenfassung", level=1)
    summary = [
        ("Dokument", doc_name),
        ("Erstellt am", date.today().strftime("%d.%m.%Y")),
        ("GoÄ-Abgleich", f"{meta.get('goae_old', '–')} → {meta.get('goae_new', '–')}"),
        ("KI-Modell", meta.get("model", "–")),
        ("Übernommene Änderungen", str(len(applied_updates))),
        ("davon durch Fachbereich angepasst", str(n_adjusted)),
    ]
    if has_requirements:
        n_conflict = sum(1 for c in requirement_checks if c.status == "widerspruch_zur_neuen_goae")
        summary += [
            ("Kundenvorgaben", ", ".join(meta.get("requirements_sources") or []) or "–"),
            ("Vorgaben angewendet", f"{sum(1 for c in requirement_checks if c.used_in)} von {len(requirement_checks)}"),
            ("Vorgaben im Widerspruch zur neuen GoÄ", str(n_conflict)),
            ("Lücken in den Vorgaben", str(len(requirement_gaps))),
        ]
    else:
        summary.append(("Kundenvorgaben", "keine übergeben – Formulierung ausschließlich auf Basis der GoÄ-Analyse"))
    _kv_table(summary)

    doc.add_heading("Übersicht der Änderungen", level=1)
    overview = doc.add_table(rows=1, cols=5)
    overview.style = "Table Grid"
    for cell, head in zip(overview.rows[0].cells, ["Nr.", "Fundstelle", "GoÄ-Bezug", "Vorgaben", "Status"]):
        cell.paragraphs[0].add_run(head).bold = True
    for i, u in enumerate(applied_updates):
        adjusted = _adjusted(i, u)
        row = overview.add_row().cells
        row[0].text = str(i + 1)
        row[1].text = f"{u.clause_reference} (Abschn. {u.document_section})" if u.document_section else u.clause_reference
        row[2].text = "; ".join(goae_basis_labels(u)) or "–"
        row[3].text = ", ".join(u.applied_requirements) or ("keine Vorgabe vorhanden" if has_requirements else "–")
        row[4].text = "durch Fachbereich angepasst" if adjusted else "KI-Vorschlag übernommen"

    doc.add_heading("Änderungen im Detail", level=1)
    for i, u in enumerate(applied_updates):
        adjusted = _adjusted(i, u)
        original_proposal = original_proposals[i] if adjusted else u.proposed_text
        doc.add_heading(f"{i + 1}. {u.clause_reference}", level=2)
        rows = [
            ("Fundstelle", f"Abschnitt {u.document_section}" if u.document_section else "–"),
            ("Originaltext", u.original_excerpt),
            ("Neuer Text", u.proposed_text),
            ("Begründung", u.reasoning),
            ("GoÄ-Bezug", "; ".join(goae_basis_labels(u)) or "–"),
        ]
        if has_requirements:
            if u.applied_requirements:
                rows.append(("Angewandte Vorgaben", ", ".join(u.applied_requirements)
                             + (f" – {u.requirement_note}" if u.requirement_note else "")))
            else:
                rows.append(("Angewandte Vorgaben", "Keine Vorgabe vorhanden – siehe Abschnitt „Lücken in den Vorgaben“."))
        if adjusted:
            rows.append(("Status", "Durch Fachbereich angepasst (Human-in-the-Loop)"))
            rows.append(("Ursprünglicher KI-Vorschlag", original_proposal))
        else:
            rows.append(("Status", "KI-Vorschlag vom Fachbereich unverändert übernommen"))
        _kv_table(rows)

    if has_requirements:
        doc.add_heading("Abdeckung der Kundenvorgaben", level=1)
        t = doc.add_table(rows=1, cols=4)
        t.style = "Table Grid"
        for cell, head in zip(t.rows[0].cells, ["Vorgabe", "Status", "Angewendet in", "Kommentar"]):
            cell.paragraphs[0].add_run(head).bold = True
        for c in requirement_checks:
            row = t.add_row().cells
            row[0].text = f"{c.requirement.id} – {c.requirement.title}"
            row[1].text = STATUS_LABELS.get(c.status, c.status)
            row[2].text = ", ".join(c.used_in) or "–"
            row[3].text = c.comment or "–"

        doc.add_heading("Lücken in den Vorgaben – Formulierungsvorschläge zur Ergänzung", level=1)
        if not requirement_gaps:
            doc.add_paragraph("Keine Lücken identifiziert.")
        for j, g in enumerate(requirement_gaps, 1):
            doc.add_heading(f"Lücke {j}: {g.get('gap_topic', '')}", level=2)
            gap_rows = [
                ("Fundstelle", f"Abschnitt {g['document_section']}" if g.get("document_section") else "dokumentweit"),
                ("Beschreibung", g.get("description", "")),
                ("Vorgeschlagene neue Vorgabe", g.get("accepted_text") or g.get("suggested_requirement_text", "")),
            ]
            gap_rows.append(("Status", f"Als {g['accepted_as']} in die Richtlinien übernommen"
                             if g.get("accepted_as") else "Offen – noch nicht in die Richtlinien übernommen"))
            _kv_table(gap_rows)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


COMMENT_AUTHOR = "GoÄ Intelligence Layer"


def apply_updates_docx_inplace(
    original_bytes: bytes, approved_updates: list[ValidatedUpdate], mark_changes: bool = False,
    with_comments: bool = True, track_changes: bool = False,
) -> tuple[bytes, list[str]]:
    """Bearbeitet das Original-.docx direkt (Original-Stil bleibt erhalten).
    Zwei Strategien:
    1. Exakt-Treffer: excerpt passt in einen einzelnen Absatz -> chirurgischer Replace
       (vor/nach dem Zitat bleibt erhalten).
    2. Anker-Fallback: excerpt ueberspannt mehrere Absaetze (Klausel-Header + Body in
       getrennten Paragraphen) -> laengste Zeile des Excerpts lokalisiert den Anker-
       Absatz, dessen gesamter Inhalt durch proposed_text ersetzt wird.
    Tabellenzellen werden via _iter_all_paragraphs einbezogen.
    Mit mark_changes=True (und with_comments) bekommt jede Aenderung zusaetzlich einen
    Word-Kommentar mit Begruendung, GoÄ-Bezug und angewandten Kundenvorgaben.
    Mit track_changes=True entsteht ein Dokument im Word-Modus "Aenderungen nachverfolgen":
    alter Text als echte Loeschung (w:del), neuer Text als Einfuegung (w:ins) - der Fachbereich
    kann jede Aenderung in Word einzeln annehmen oder ablehnen (Ueberpruefen > Annehmen)."""
    import copy
    import io
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    from docx.text.run import Run

    warnings: list[str] = []
    doc = Document(io.BytesIO(original_bytes))

    # Track-Changes nutzt dieselbe "Alttext behalten"-Logik wie mark_changes, rendert sie aber als
    # Word-Revisionen statt als Durchstreichung/Gelbmarkierung. Die Runs werden hier nur gesammelt
    # und erst NACH allen Ersetzungen (und Kommentaren) in w:del / w:ins eingepackt.
    mark_changes = mark_changes or track_changes
    _del_runs: list = []
    _ins_runs: list = []
    sep = "" if track_changes else " "

    def _mark_old(run) -> None:
        if track_changes:
            _del_runs.append(run._r)
        else:
            run.font.strike = True

    def _mark_new(run) -> None:
        if track_changes:
            _ins_runs.append(run._r)
        else:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    def _add_run(para, text: str, ref_run=None, strike: bool = False, highlight: bool = False):
        """Fuegt Run zu para hinzu und kopiert Schriftstil aus ref_run, falls vorhanden.
        Gibt den neuen Run zurueck (Anker fuer den Begruendungs-Kommentar)."""
        if not text:
            return None
        run = para.add_run(text)
        if ref_run is not None:
            run.font.name = ref_run.font.name
            run.font.size = ref_run.font.size
            run.font.bold = ref_run.font.bold
            run.font.italic = ref_run.font.italic
        if strike:
            _mark_old(run)
        if highlight:
            _mark_new(run)
        return run

    def _split_run(run, at: int):
        """Teilt einen Run an Zeichenposition at; liefert den rechten Teil (Format bleibt in beiden)."""
        new_r = copy.deepcopy(run._r)
        run._r.addnext(new_r)
        right = Run(new_r, run._parent)
        text = run.text
        run.text, right.text = text[:at], text[at:]
        return right

    def _replace_range(para, start: int, end: int, proposed: str) -> bool:
        """Formaterhaltend: nur die Runs im Bereich [start, end) werden angefasst - Aufzählungs-
        zeichen, Hochstellungen und Schrift außerhalb bleiben unverändert. Positionen beziehen
        sich auf "".join(run.text). Liefert False, wenn nichts im Bereich liegt, sonst den neu
        eingefuegten Run (bzw. True, wenn kein neuer Text eingefuegt wurde)."""
        pos, hit = 0, []
        for run in list(para.runs):
            length = len(run.text)
            run_start, run_end = pos, pos + length
            pos = run_end
            if length == 0 or run_end <= start or run_start >= end:
                continue
            if run_start < start:
                run = _split_run(run, start - run_start)
                run_start = start
            if run_end > end:
                _split_run(run, end - run_start)
            hit.append(run)
        if not hit:
            return False
        ref = max(hit, key=lambda r: len(r.text))
        if mark_changes:
            for r in hit:
                _mark_old(r)
        else:
            for r in hit:
                r.text = ""
        if proposed:
            new_run = para.add_run((sep if mark_changes else "") + proposed)
            if ref._r.rPr is not None:
                new_run._r.insert(0, copy.deepcopy(ref._r.rPr))
            new_run.font.strike = False
            new_run.font.superscript = False
            new_run.font.subscript = False
            if mark_changes:
                _mark_new(new_run)
            hit[-1]._r.addnext(new_run._r)
            return new_run
        return True

    def _runs_text(para) -> str:
        return "".join(r.text for r in para.runs)

    def _apply_to_para(target_para, excerpt: str, proposed: str) -> None:
        """Strategie 1: exakter Replace innerhalb eines Absatzes (vor/nach bleibt)."""
        start = _runs_text(target_para).find(excerpt)
        if start >= 0:
            res = _replace_range(target_para, start, start + len(excerpt), proposed)
            if res:
                return res
        ref_run = target_para.runs[0] if target_para.runs else None
        before, _, after = target_para.text.partition(excerpt)
        for r in list(target_para.runs):
            r.text = ""
        _add_run(target_para, before, ref_run)
        if mark_changes:
            _add_run(target_para, excerpt, ref_run, strike=True)
            new_run = _add_run(target_para, sep + proposed, ref_run, highlight=True)
        else:
            new_run = _add_run(target_para, proposed, ref_run)
        _add_run(target_para, after, ref_run)
        return new_run

    def _apply_anchor(anchor_para, original_text: str, proposed: str) -> None:
        """Strategie 2: ersetzt gesamten Absatz-Inhalt (original_text VOR dem Loeschen
        sichern, damit mark_changes den Alttext noch anzeigen kann)."""
        ref_run = anchor_para.runs[0] if anchor_para.runs else None
        for r in list(anchor_para.runs):
            r.text = ""
        if mark_changes:
            _add_run(anchor_para, original_text, ref_run, strike=True)
            return _add_run(anchor_para, sep + proposed, ref_run, highlight=True)
        return _add_run(anchor_para, proposed, ref_run)

    def _apply_span(span: list, proposed: str) -> None:
        """Strategie 1b: erster Absatz behaelt Text vor dem Zitat, letzter den Text danach;
        der neue Text steht einmal im ersten Absatz. Ohne mark_changes werden leer
        gewordene Folgeabsaetze entfernt."""
        last = len(span) - 1
        first_run = None
        for idx, (para, line) in enumerate(span):
            runs_txt = _runs_text(para)
            if idx == 0:
                start = runs_txt.rfind(line)
            elif idx == last:
                start = runs_txt.find(line)
            else:
                start, line = 0, runs_txt
            if start >= 0:
                res = _replace_range(para, start, start + len(line), proposed if idx == 0 else "")
                if res:
                    if idx == 0:
                        first_run = res
                    continue
            txt = para.text
            ref_run = para.runs[0] if para.runs else None
            if idx == 0:
                pos = txt.rfind(line)
            elif idx == last:
                pos = txt.find(line)
            else:
                pos, line = 0, txt
            before, after = txt[:pos], txt[pos + len(line):]
            for r in list(para.runs):
                r.text = ""
            _add_run(para, before, ref_run)
            if mark_changes:
                _add_run(para, line, ref_run, strike=True)
                if idx == 0:
                    first_run = _add_run(para, sep + proposed, ref_run, highlight=True)
            elif idx == 0:
                first_run = _add_run(para, proposed, ref_run)
            _add_run(para, after, ref_run)
        if not mark_changes:
            for para, _ in span[1:]:
                parent = para._p.getparent()
                is_only_para_in_cell = parent.tag.endswith("}tc") and len(parent.findall(para._p.tag)) == 1
                if not para.text.strip() and not is_only_para_in_cell:
                    parent.remove(para._p)
        return first_run

    # Phase 1: alle Ziel-Absaetze auf dem UNMODIFIZIERTEN Dokument bestimmen.
    # Erst danach (Phase 2) wird modifiziert. So kann kein bereits-modifizierter
    # Absatz (der alten Text als Strikethrough-Runs enthaelt) faelschlicherweise
    # als Anker fuer ein anderes Update gefunden werden.
    all_paras = list(_iter_all_paragraphs(doc))
    claimed_elems: set[int] = set()   # via p._p eindeutig - stabil ueber Wrapper-Neuerstllung hinaus

    # Einmalig: jedem Absatz die zuletzt gesehene Abschnittsnummer (z.B. "2.1", "4.1")
    # zuweisen. So kann spaeter direkt gefiltert werden, OHNE rueckwaerts durch
    # Absaetze zu scannen (was Querverweise wie "§ 4 Abs. 2.1" faelschlich matcht).
    #
    # WICHTIG - Header-Erkennung: die Nummer muss von einem TAB oder mindestens
    # zwei Leerzeichen gefolgt sein (Layout-Einrueckung echter Gliederungspunkte).
    # Ohne diese Bedingung werden Betraege und Aufzaehlungen als Abschnitts-Header
    # missdeutet ("15 Euro pro Stunde ...", "40%", "766,94 Euro bei Tarif SM 6")
    # und verschieben die Abschnitts-Zuordnung aller folgenden Absaetze.
    para_sections: list[Optional[str]] = []
    _cur_sec: Optional[str] = None
    for _p in all_paras:
        _ptxt = _p.text.strip()
        if len(_ptxt) < 100:
            _sm = re.match(r"^(\d+(?:\.\d+)*)\.?(?:\t|\s{2,})", _ptxt)
            if _sm:
                _cur_sec = _sm.group(1)
        para_sections.append(_cur_sec)

    # Nur Abschnitte, die im Dokument tatsaechlich als Header erkannt wurden,
    # taugen als Filterkriterium. Bei Dokumenten ohne erkennbare Gliederung
    # (keine Tab-Einrueckung) bleibt das Verhalten wie ohne Abschnitts-Logik.
    known_sections = {s for s in para_sections if s is not None}

    def _section_of(u) -> Optional[str]:
        """Abschnittsnummer bestimmen: PRIMAER aus dem strukturierten Feld
        'document_section' (von Claude explizit geliefert - zuverlaessig, siehe
        TOOL_SCHEMA). FALLBACK auf Regex in clause_reference fuer Altdaten/Faelle,
        in denen document_section leer blieb. Nur Abschnitte, die im Dokument
        tatsaechlich als Header erkannt wurden, zaehlen - sonst keine Filterung."""
        candidates = []
        doc_sec = getattr(u, "document_section", "") or ""
        m1 = re.search(r"(\d+\.\d+)", doc_sec)
        if m1:
            candidates.append(m1.group(1))
        m2 = re.search(r"(\d+\.\d+)", u.clause_reference)
        if m2:
            candidates.append(m2.group(1))
        for c in candidates:
            if c in known_sections:
                return c
        return None

    # Wie viele Updates konkurrieren um denselben (Abschnitt, Zitat)? Steht dem
    # Zitat in einem Abschnitt nur EIN Update gegenueber, werden dort alle
    # Vorkommen ersetzt (korrekt fuer Klauseln wie "... (SM 6 und SM 7)").
    # Konkurrieren mehrere Updates, bekommt jedes genau EINE Fundstelle - sonst
    # nimmt das erste Update den anderen ihre Stelle weg und diese weichen dann
    # in fremde Abschnitte aus.
    group_counts: dict = {}
    for _u in approved_updates:
        if not _u.valid:
            continue
        _k = (_section_of(_u), _u.original_excerpt.strip())
        group_counts[_k] = group_counts.get(_k, 0) + 1

    # Liste von (update, strategy, target_or_targets)
    plan: list[tuple] = []

    for u in approved_updates:
        if not u.valid:
            continue

        section_num = _section_of(u)
        # Bei Konkurrenz um dieselbe Textstelle: nur eine Fundstelle beanspruchen.
        one_only = group_counts.get((section_num, u.original_excerpt.strip()), 0) > 1

        # Strategie 1: excerpt passt in einen einzelnen Absatz.
        matching = [
            (i, p) for i, p in enumerate(all_paras)
            if u.original_excerpt in p.text and id(p._p) not in claimed_elems
        ]
        # Section-aware und STRIKT: nennt die Klausel einen Abschnitt, wird
        # ausschliesslich dort ersetzt. Ist dort keine freie Fundstelle mehr,
        # darf NICHT in einen fremden Abschnitt ausgewichen werden (das liess
        # zuvor §4.1-Texte in §2.1 landen) - dann greift Strategie 2 bzw. es
        # bleibt bei einer Warnung.
        if section_num is not None:
            in_section = [(i, p) for i, p in matching if para_sections[i] == section_num]
            # Ausnahme: Steht das Zitat im GANZEN Dokument genau einmal, ist die Stelle eindeutig.
            # Dokumente mit mehreren Tarifen (B 540: BK, BKH2, BX, BEX) beginnen die Nummerierung
            # neu, dort passt die automatisch erkannte Abschnittsnummer oft nicht.
            occurrences = sum(u.original_excerpt in p.text for p in all_paras)
            matching = in_section or (matching if occurrences == 1 else [])

        if matching:
            if one_only:
                matching = matching[:1]
            targets = [p for _, p in matching]
            for p in targets:
                claimed_elems.add(id(p._p))
            plan.append((u, "s1", targets))
            continue

        # Strategie 1b: Excerpt ueberspannt mehrere aufeinanderfolgende Absaetze
        # (extract_docx_text trennt Absaetze mit "\n"). Alle abgedeckten Absaetze
        # werden ersetzt - sonst bliebe der Rest des alten Satzes stehen.
        span = _find_paragraph_span(u.original_excerpt, all_paras, para_sections, section_num, claimed_elems)
        if not span and section_num is not None:
            # Wie oben: nur ausweichen, wenn das mehrzeilige Zitat im Dokument eindeutig ist.
            all_spans = _find_paragraph_spans(u.original_excerpt, all_paras, para_sections, None, set())
            if len(all_spans) == 1:
                span = _find_paragraph_span(u.original_excerpt, all_paras, para_sections, None, claimed_elems)
        if span:
            for p, _ in span:
                claimed_elems.add(id(p._p))
            plan.append((u, "span", span))
            continue

        # Strategie 2: laengste Zeile (>15 Zeichen) des Excerpts als Anker.
        # Bereits beanspruchte Absaetze werden uebersprungen.
        excerpt_lines = sorted(
            (l.strip() for l in u.original_excerpt.split("\n") if len(l.strip()) > 15),
            key=len, reverse=True,
        )

        anchor = None
        for line in excerpt_lines:
            candidates = [
                (i, p) for i, p in enumerate(all_paras)
                if line in p.text and id(p._p) not in claimed_elems
            ]
            # Auch hier strikt: kein Ausweichen in fremde Abschnitte.
            if section_num is not None:
                candidates = [(i, p) for i, p in candidates if para_sections[i] == section_num]
            if not candidates:
                continue

            anchor = candidates[0][1]
            break

        if not anchor:
            warnings.append(f'"{u.clause_reference}": nicht im Dokument lokalisierbar -- uebersprungen.')
            continue

        claimed_elems.add(id(anchor._p))
        plan.append((u, "s2", anchor))

    def _comment(u, run) -> None:
        """Begruendung als Word-Kommentar an die neu eingefuegte Textstelle haengen (nur in der
        markierten Fassung). Fehler hier duerfen die eigentliche Ersetzung nicht kippen."""
        if not (mark_changes and with_comments and isinstance(run, Run)):
            return
        try:
            doc.add_comment(run, text=build_change_comment(u), author=COMMENT_AUTHOR, initials="GIL")
        except Exception as e:
            warnings.append(f'"{u.clause_reference}": Begründungs-Kommentar nicht gesetzt ({e}).')

    # Phase 2: Modifikationen anwenden (Dokument jetzt tatsaechlich veraendern).
    for u, strategy, target in plan:
        if strategy == "s1":
            for target_para in target:
                try:
                    _comment(u, _apply_to_para(target_para, u.original_excerpt, u.proposed_text))
                except Exception as e:
                    warnings.append(f'"{u.clause_reference}": Ersetzung fehlgeschlagen ({e}) -- uebersprungen.')
        elif strategy == "span":
            try:
                _comment(u, _apply_span(target, u.proposed_text))
            except Exception as e:
                warnings.append(f'"{u.clause_reference}": Mehr-Absatz-Ersetzung fehlgeschlagen ({e}) -- uebersprungen.')
        else:
            try:
                original_text = target.text
                _comment(u, _apply_anchor(target, original_text, u.proposed_text))
            except Exception as e:
                warnings.append(f'"{u.clause_reference}": Anker-Ersetzung fehlgeschlagen ({e}) -- uebersprungen.')

    if track_changes:
        _wrap_revisions(_del_runs, _ins_runs)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), warnings


def _wrap_revisions(del_runs: list, ins_runs: list) -> None:
    """Packt Runs in Word-Revisionen ein: w:del (Text wird zu w:delText) bzw. w:ins. Autor und
    Zeitstempel erscheinen in Word im Ueberpruefen-Bereich."""
    from datetime import datetime, timezone
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rev_id = 9000  # eigener Nummernkreis, kollidiert nicht mit Kommentar-IDs

    def _wrap(r_elm, tag: str) -> None:
        nonlocal rev_id
        if r_elm.getparent() is None:
            return
        rev_id += 1
        w = OxmlElement(tag)
        w.set(qn("w:id"), str(rev_id))
        w.set(qn("w:author"), COMMENT_AUTHOR)
        w.set(qn("w:date"), stamp)
        r_elm.addprevious(w)
        w.append(r_elm)

    for r_elm in del_runs:
        for t in list(r_elm.iter(qn("w:t"))):
            t.tag = qn("w:delText")
        for t in list(r_elm.iter(qn("w:instrText"))):
            t.tag = qn("w:delInstrText")
        _wrap(r_elm, "w:del")
    for r_elm in ins_runs:
        _wrap(r_elm, "w:ins")


def _find_paragraph_span(excerpt: str, all_paras: list, para_sections: list, section_num, claimed: set):
    """Erste Fundstelle von _find_paragraph_spans oder None."""
    spans = _find_paragraph_spans(excerpt, all_paras, para_sections, section_num, claimed, first_only=True)
    return spans[0] if spans else None


def _find_paragraph_spans(excerpt: str, all_paras: list, para_sections: list, section_num, claimed: set,
                          first_only: bool = False) -> list:
    """Sucht aufeinanderfolgende (nicht-leere) Absaetze, die das mehrzeilige Zitat exakt
    abdecken: erste Zeile = Ende des ersten Absatzes, mittlere Zeilen = ganze Absaetze,
    letzte Zeile = Anfang des letzten Absatzes. Liefert eine Liste von [(paragraph, zeile), ...]."""
    lines = [l.strip() for l in excerpt.split("\n") if l.strip()]
    if len(lines) < 2:
        return []
    nonempty = [i for i, p in enumerate(all_paras) if p.text.strip()]
    n = len(lines)
    spans = []
    for k in range(len(nonempty) - n + 1):
        idxs = nonempty[k:k + n]
        if any(id(all_paras[i]._p) in claimed for i in idxs):
            continue
        if section_num is not None and para_sections[idxs[0]] != section_num:
            continue
        texts = [all_paras[i].text.strip() for i in idxs]
        if not texts[0].endswith(lines[0]) or not texts[-1].startswith(lines[-1]):
            continue
        if all(texts[j] == lines[j] for j in range(1, n - 1)):
            spans.append([(all_paras[i], lines[j]) for j, i in enumerate(idxs)])
            if first_only:
                break
    return spans


def _iter_all_paragraphs(doc):
    """Liefert ALLE Absaetze in VISUELLER Dokumentreihenfolge (Body-Paragraphen
    und Tabellenzellen verschachtelt, nicht getrennt). Wichtig: die fruehre
    Variante (erst alle doc.paragraphs, dann alle Tabellen) bricht die
    Abschnitts-Erkennung in para_sections, weil alle Section-Header zuerst
    verarbeitet werden und anschliessend ALLE Tabellen-Absaetze den zuletzt
    gesehenen Header erben - unabhaengig davon, in welchem Abschnitt sie stehen."""
    from docx.oxml.ns import qn as _qn
    from docx.text.paragraph import Paragraph as _Para

    def _walk(parent_elm):
        for child in parent_elm:
            if child.tag == _qn("w:p"):
                yield _Para(child, doc)
            elif child.tag == _qn("w:tbl"):
                for tr in child.iterchildren(_qn("w:tr")):
                    for tc in tr.iterchildren(_qn("w:tc")):
                        yield from _walk(tc)

    yield from _walk(doc.element.body)


def extract_docx_text(file_obj) -> str:
    """Extrahiert den Volltext aus einem hochgeladenen .docx (BytesIO-artiges
    Objekt). Schliesst Tabellenzellen explizit ein (siehe _iter_all_paragraphs),
    damit Claude bei AVBs mit Tabellenstruktur den vollstaendigen Klauseltext sieht."""
    from docx import Document

    file_obj.seek(0)
    doc = Document(file_obj)
    return "\n".join(p.text for p in _iter_all_paragraphs(doc) if p.text.strip())


def load_programmatic_mappings(mapping_path: Optional[str] = None, uploaded_file=None) -> dict:
    """Lädt ein optionales Mapping (Ziffer -> vorgeschlagener Text) entweder
    von der Festplatte oder aus einem hochgeladenen JSON-File. Erwartetes Format:
    { "123": "Neuer Text für Ziffer 123", ... }
    Wenn nichts gefunden wird, wird ein leerer Dict zurückgegeben.
    """
    mappings = {}
    try:
        if uploaded_file is not None:
            # uploaded_file ist ein BytesIO-ähnliches Objekt
            uploaded_file.seek(0)
            mappings = json.load(uploaded_file)
        elif mapping_path and os.path.exists(mapping_path):
            with open(mapping_path, "r", encoding="utf-8") as fh:
                mappings = json.load(fh)
    except Exception:
        mappings = {}
    return mappings


def analyze_avb_programmatic(avb_text: str, goae_reform_summary: str, mappings: Optional[dict] = None) -> dict:
    """Eine einfache, deterministische Heuristik-basierte Erkennung von
    betroffenen Klauseln, die OHNE Claude/Anthropic arbeitet.

    Die Funktion sucht im Dokument nach Erwähnungen von 'Ziffer <num>' und
    erzeugt für jede gefundene Ziffer einen Vorschlag. Wenn ein Mapping für
    die Ziffer vorhanden ist, wird dieser Text als konkreter Vorschlag
    verwendet, ansonsten wird ein markierender Hinweistext vorgeschlagen,
    der die Fachabteilung zur manuellen Anpassung auffordert.

    Rückgabeformat entspricht dem von `analyze_avb` (Liste von updates).
    """
    if mappings is None:
        mappings = {}

    # robuste Satz-Aufteilung (einfacher Ansatz)
    sentences = re.split(r'(?<=[\.!?])\s+', avb_text)

    seen_codes = set()
    updates = []

    code_re = re.compile(r"\bZiffer\s+(\d{1,4})\b", flags=re.IGNORECASE)

    for sent in sentences:
        matches = [
            m.group(1)
            for m in code_re.finditer(sent)
            if not _GOZ_TAIL.match(sent[m.end():m.end() + _GOZ_EXCLUDE_WINDOW])
        ]
        if not matches:
            continue
        for code in matches:
            code_norm = str(int(code))
            if code_norm in seen_codes:
                continue
            seen_codes.add(code_norm)

            original = sent.strip()

            if code_norm in mappings and mappings.get(code_norm):
                proposed = mappings[code_norm]
                reasoning = f"Mapping gefunden für Ziffer {code_norm}; Vorschlag aus Mapping angewendet."
            else:
                proposed = (
                    original
                    + " (Hinweis: Dieser Satz enthält eine GOÄ-Referenz. Bitte manuell an die GOÄ-Reform anpassen oder dynamisch auf 'jeweils geltende Fassung' verweisen.)"
                )
                reasoning = f"Detektierte Erwähnung von Ziffer {code_norm}; generischer Prüfhinweis vorgeschlagen."

            updates.append(
                {
                    "clause_reference": f"Ziffer {code_norm}",
                    "original_excerpt": original,
                    "proposed_text": proposed,
                    "reasoning": reasoning,
                    "related_goae_codes": [code_norm],
                }
            )

    return {"updates": updates}
