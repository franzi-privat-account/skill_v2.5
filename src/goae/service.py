"""Service-Schicht der AVB-Pipeline ohne Streamlit (GO-4).

Analyse, deterministische Validierung und Sortierung der Vorschlaege. Der Code ist aus
`ui/app.py` uebernommen, Rueckgabeformen bleiben gleich. Modell-Client, `llm_logger` und
Prompts bleiben unveraendert.
"""
import io
import re
from dataclasses import dataclass
from typing import Callable, Optional

from goae.avb.avb_coverage_check import CoverageReport, check_coverage
from goae.avb.avb_requirements import check_requirement_refs, format_requirements_block
from goae.avb.avb_updater import (
    analyze_avb_agentic,
    apply_updates_docx_inplace,
    build_change_protocol_docx,
    extract_docx_text,
    validate_avb_updates,
)
from goae.core import llm_logger


def read_document(name: str, raw_bytes: bytes) -> dict:
    """Liest den Text eines .docx. Keine Pruefung von Typ oder Groesse (wie bisher in der Oberflaeche)."""
    return {"name": name, "text": extract_docx_text(io.BytesIO(raw_bytes)), "raw_bytes": raw_bytes}


def analyze_document(
    doc: dict,
    version_old: str,
    version_new: str,
    *,
    requirements: Optional[list] = None,
    requirement_sources: Optional[list] = None,
    api_key: Optional[str] = None,
    on_profiler_done: Optional[Callable] = None,
    analyze_fn: Optional[Callable] = None,
) -> dict:
    """Analysiert ein Dokument (Analyse, dann deterministische Validierung).

    api_key: Uebergang, wird unveraendert an die Analyse durchgereicht und nie geloggt
    (offene Entscheidung "Modellzugang").
    analyze_fn: nur fuer Tests, ersetzt `analyze_avb_agentic`. Die Oberflaeche uebergibt sie nie.

    Rueckgabe: Ergebnis-Dict wie `st.session_state["avb_results"]` plus `proposals`
    (validierte Vorschlaege, nur Rueckgabe fuer Aufrufer ohne Oberflaeche).
    """
    requirements = requirements or []
    requirement_sources = requirement_sources or []
    fn = analyze_fn or analyze_avb_agentic
    requirements_block = format_requirements_block(requirements) if requirements else None

    with llm_logger.run("GoÄ-Analyse", document=doc["name"],
                        version_old=version_old, version_new=version_new,
                        requirements=", ".join(requirement_sources) or "keine"):
        response = fn(
            doc["text"], version_old, version_new, api_key=api_key,
            on_profiler_done=on_profiler_done,
            requirements_block=requirements_block,
        )
        proposals = validate_avb_updates(doc["text"], response["updates"])
        llm_logger.log_event("GoÄ Validierung (deterministisch)", "validation", {
            "proposals": [
                {"clause": u.clause_reference, "section": u.document_section, "valid": u.valid,
                 "found_in_document": u.found_in_document, "is_noop": u.is_noop, "note": u.note}
                for u in proposals
            ],
        })

    return {
        "name": doc["name"],
        "text": doc["text"],
        "updates": response["updates"],
        "usage": response.get("usage", {}),
        "profiler_usage": response.get("profiler_usage"),
        "updater_usage": response.get("updater_usage"),
        "profiled_codes": response.get("profiled_codes"),
        "profiled_concepts": response.get("profiled_concepts"),
        "raw_bytes": doc["raw_bytes"],
        "requirements": requirements,
        "requirement_sources": requirement_sources,
        "requirement_gaps": response.get("requirement_gaps", []) if requirements else [],
        "requirement_assessment": response.get("requirement_assessment", []) if requirements else [],
        "version_old": version_old,
        "version_new": version_new,
        "model": llm_logger.current_model(),
        "proposals": proposals,
    }


def _clause_sort_key(u) -> tuple:
    """Chronologisch nach Abschnittsnummer: primaer `document_section`, Fallback `clause_reference`."""
    m = re.search(r"(\d+(?:\.\d+)*)", getattr(u, "document_section", "") or "") \
        or re.search(r"(\d+(?:\.\d+)*)", u.clause_reference)
    if not m:
        return (999,)
    return tuple(int(p) for p in m.group(1).split("."))


def split_proposals(result: dict) -> tuple[list, list]:
    """Validiert aus `text` und `updates` und teilt in (gueltig_sortiert, verworfen)."""
    validated = validate_avb_updates(result["text"], result["updates"])
    valid = sorted((u for u in validated if u.valid), key=_clause_sort_key)
    rejected = [u for u in validated if not u.valid]
    return valid, rejected


@dataclass
class DocumentChecks:
    """Deterministische Pruefungen eines Dokuments.

    coverage: Abdeckungspruefung ueber die rohen Updates.
    requirements: Ergebnis von `check_requirement_refs` ({"checks", "unknown_refs"}),
    `None` ohne aktive Vorgaben.
    """
    coverage: CoverageReport
    requirements: Optional[dict]


def check_document(result: dict, version_old: str, version_new: str) -> DocumentChecks:
    """Abdeckungspruefung und, wenn Vorgaben aktiv sind, Vorgabenpruefung.

    Die Vorgabenpruefung nutzt nur die gueltigen, sortierten Vorschlaege aus `split_proposals`.
    Die Versionen sind Pflichtparameter (keine Vorbelegung).
    """
    coverage = check_coverage(result["text"], result["updates"], version_old, version_new)
    requirements = result.get("requirements") or []
    req_check = None
    if requirements:
        valid, _ = split_proposals(result)
        req_check = check_requirement_refs(requirements, valid, result.get("requirement_assessment"))
    return DocumentChecks(coverage=coverage, requirements=req_check)


@dataclass
class ExportFiles:
    """Ergebnis des Exports. `protocol` ist optional: scheitert nur das Protokoll, bleiben die
    drei Word-Fassungen erhalten und `protocol_error` enthaelt die Fehlermeldung."""
    tracked: bytes
    clean: bytes
    marked: bytes
    protocol: Optional[bytes]
    protocol_error: Optional[str]
    warnings: list


def export_document(
    result: dict,
    selected_updates: list,
    original_proposals: list,
    requirement_check: Optional[dict],
) -> ExportFiles:
    """Erzeugt die drei Word-Fassungen und das Aenderungsprotokoll.

    selected_updates: ausgewaehlte Vorschlaege in finaler (ggf. HITL-angepasster) Fassung.
    original_proposals: urspruengliche KI-Vorschlaege, positionsgleich.
    requirement_check: `DocumentChecks.requirements` (wird nicht neu berechnet), `None` ohne Vorgaben.
    Nur ein Fehler beim Protokoll wird gefangen; Fehler beim Bearbeiten der Word-Dateien
    laufen nach oben.
    """
    raw = result["raw_bytes"]
    clean, clean_warnings = apply_updates_docx_inplace(raw, selected_updates, mark_changes=False)
    marked, marked_warnings = apply_updates_docx_inplace(raw, selected_updates, mark_changes=True)
    tracked, tracked_warnings = apply_updates_docx_inplace(raw, selected_updates, track_changes=True)
    warnings = sorted(set(clean_warnings + marked_warnings + tracked_warnings))

    protocol, protocol_error = None, None
    try:
        protocol = build_change_protocol_docx(
            result["name"],
            selected_updates,
            original_proposals,
            meta={
                "goae_old": result.get("version_old", ""),
                "goae_new": result.get("version_new", ""),
                "model": result.get("model", ""),
                "requirements_sources": result.get("requirement_sources") or [],
            },
            requirement_checks=requirement_check["checks"] if requirement_check else None,
            requirement_gaps=result.get("requirement_gaps") if requirement_check else None,
        )
    except Exception as e:
        protocol_error = str(e)

    return ExportFiles(tracked=tracked, clean=clean, marked=marked, protocol=protocol,
                       protocol_error=protocol_error, warnings=warnings)
