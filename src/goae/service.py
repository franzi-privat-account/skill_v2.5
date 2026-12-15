"""Service-Schicht der AVB-Pipeline ohne Streamlit (GO-4).

Analyse, deterministische Validierung und Sortierung der Vorschlaege. Der Code ist aus
`ui/app.py` uebernommen, Rueckgabeformen bleiben gleich. Modell-Client, `llm_logger` und
Prompts bleiben unveraendert.
"""
import io
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Optional

from goae.avb.avb_coverage_check import CoverageReport, check_coverage
from goae.avb.avb_requirements import Requirement, check_requirement_refs, format_requirements_block
from goae.avb.avb_updater import (
    analyze_avb_agentic,
    apply_updates_docx_inplace,
    build_change_protocol_docx,
    build_goae_reform_summary,  # noqa: F401  (weitergereicht an die Oberflaeche)
    ValidatedUpdate,
    extract_docx_text,
    validate_avb_updates,
)
from goae.config import ROOT
from goae.core import llm_logger, store

# Speicherfunktionen (`store_document`, `load_document`, `save_analysis`, `load_analysis`, GO-28) sind
# oeffentlich fuer Nicht-UI-Aufrufer und bewusst nicht in `__all__`, das die Schnittstelle der
# Oberflaeche festlegt.
# Oeffentliche Schnittstelle fuer die Oberflaeche. Die uebrigen Namen (importierte Funktionen aus
# goae.avb) sind Implementierungsdetail; tests/test_architecture.py verbietet der UI ihre Nutzung.
__all__ = [
    "read_document", "analyze_document", "split_proposals", "check_document", "export_document",
    "run_golden_test_set", "DocumentChecks", "ExportFiles",
    "build_goae_reform_summary",  # Ausnahme: toter Code beim Analysestart in der Oberflaeche
]


def read_document(name: str, raw_bytes: bytes) -> dict:
    """Liest den Text eines .docx. Keine Pruefung von Typ oder Groesse (wie bisher in der Oberflaeche)."""
    return {"name": name, "text": extract_docx_text(io.BytesIO(raw_bytes)), "raw_bytes": raw_bytes}


def store_document(name: str, raw_bytes: bytes) -> str:
    """Speichert ein Dokument dauerhaft und gibt seine ID zurueck (GO-28).

    Die Datei liegt nach SHA-256 benannt im Dokumentenspeicher, der Originalname nur in der Datenbank.
    Keine Pruefung von Typ oder Groesse (Folge-Story Upload-Limits)."""
    return store.put_document(name, raw_bytes)


def load_document(document_id: str) -> dict:
    """Laedt ein gespeichertes Dokument nur ueber seine ID (nur .docx).

    Rueckgabe wie `read_document` (`name`, `text`, `raw_bytes`) plus `document_id`. Der Text wird mit
    `extract_docx_text` gelesen; andere Dateitypen schlagen wie bei `read_document` fehl."""
    stored = store.get_document(document_id)
    doc = read_document(stored["name"], stored["raw_bytes"])
    doc["document_id"] = stored["id"]
    return doc


# Felder, die nicht in der Payload stehen: Versionen und Modell nur in den Spalten, `name` kommt aus
# dem Dokument, `text` und `raw_bytes` aus dem Dokumentenspeicher (je Feld genau eine Quelle).
_NOT_IN_PAYLOAD = ("text", "raw_bytes", "name", "version_old", "version_new", "model")
_DATACLASS_LISTS = {"proposals": ValidatedUpdate, "requirements": Requirement}


def save_analysis(document_id: str, result: dict) -> str:
    """Speichert ein Ergebnis von `analyze_document` zum Dokument `document_id` und gibt die Analyse-ID zurueck.

    `result` muss `proposals`, `version_old`, `version_new` und `model` enthalten. Die Payload ist das
    Ergebnis ohne `text`, `raw_bytes`, `name`, `version_old`, `version_new` und `model`. `proposals`
    (`ValidatedUpdate`) und `requirements` (`Requirement`) werden per `dataclasses.asdict` zu Dicts.
    Versionen und Modell gehen nur in die Spalten.

    Grenzen der JSON-Speicherung ("verlustfrei" gilt fuer die heutigen Ergebnisformen): nur String-Schluessel
    (andere werden von JSON still zu Strings), Tupel werden zu Listen, NaN/Infinity werden abgelehnt.
    Nicht serialisierbare Werte ergeben einen `ValueError`, der nur den obersten Schluessel nennt
    (ohne Wert, ohne Cause und Context)."""
    bad_key = None
    for key in ("proposals", "version_old", "version_new", "model"):
        if key not in result:
            bad_key = key
            break
    payload: dict = {}
    if bad_key is None:
        for key, value in result.items():
            if key in _NOT_IN_PAYLOAD:
                continue
            try:
                if key in _DATACLASS_LISTS:
                    value = [asdict(item) for item in value]
                json.dumps(value, allow_nan=False)
            except Exception:  # bewusst breit: weder Wert noch Ausnahmetext verlassen diese Stelle
                bad_key = key
                break
            payload[key] = value
    if bad_key is not None:
        raise ValueError(f"Analyse nicht speicherbar (Schluessel: {bad_key})") from None
    return store.put_analysis(document_id, payload, version_old=result["version_old"],
                              version_new=result["version_new"], model=result["model"])


def load_analysis(analysis_id: str) -> dict:
    """Laedt eine gespeicherte Analyse ueber ihre ID, in der Form von `analyze_document`.

    `proposals` sind ein **Snapshot** der beim Speichern vorliegenden validierten Vorschlaege. Beim Laden wird
    nicht neu validiert. `split_proposals` und `check_document` (und die Oberflaeche) validieren bewusst neu
    aus `text` und `updates` und lesen `proposals` nicht. Bei unveraenderten Ergebnissen stimmen beide
    ueberein (die Validierung ist deterministisch); weichen die gespeicherten Flags ab, etwa nach einer
    Aenderung der Validierungslogik, gilt fuer alle nachgelagerten Funktionen der neu validierte Stand.

    `version_old`, `version_new` und `model` kommen nur aus den Spalten, `name`, `text` und `raw_bytes`
    aus dem Dokumentenspeicher (`load_document`)."""
    row = store.get_analysis(analysis_id)
    doc = load_document(row["document_id"])
    result = dict(row["payload"])
    bad_key = None
    for key, cls in _DATACLASS_LISTS.items():
        try:
            result[key] = [cls(**item) for item in result[key]]
        except Exception:  # bewusst breit: keine Inhalte in der Fehlermeldung
            bad_key = key
            break
    if bad_key is not None:
        raise ValueError(f"Analyse nicht lesbar (Schluessel: {bad_key})") from None
    result.update(name=doc["name"], text=doc["text"], raw_bytes=doc["raw_bytes"],
                  version_old=row["version_old"], version_new=row["version_new"], model=row["model"])
    return result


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
    `result` muss `version_old` und `version_new` enthalten (sonst KeyError).
    Nur ein Fehler beim Protokoll wird gefangen; Fehler beim Bearbeiten der Word-Dateien
    laufen nach oben.
    """
    raw = result["raw_bytes"]
    clean, clean_warnings = apply_updates_docx_inplace(raw, selected_updates, mark_changes=False)
    marked, marked_warnings = apply_updates_docx_inplace(raw, selected_updates, mark_changes=True)
    tracked, tracked_warnings = apply_updates_docx_inplace(raw, selected_updates, track_changes=True)
    warnings = sorted(set(clean_warnings + marked_warnings + tracked_warnings))

    # Pflichtfelder vor dem try: ein fehlendes Feld ist ein Programmfehler und soll nicht als
    # "Protokollfehler" untergehen.
    meta = {
        "goae_old": result["version_old"],
        "goae_new": result["version_new"],
        "model": result.get("model", ""),
        "requirements_sources": result.get("requirement_sources") or [],
    }
    protocol, protocol_error = None, None
    try:
        protocol = build_change_protocol_docx(
            result["name"],
            selected_updates,
            original_proposals,
            meta=meta,
            requirement_checks=requirement_check["checks"] if requirement_check else None,
            requirement_gaps=result.get("requirement_gaps") if requirement_check else None,
        )
    except Exception as e:
        protocol_error = str(e) or type(e).__name__

    return ExportFiles(tracked=tracked, clean=clean, marked=marked, protocol=protocol,
                       protocol_error=protocol_error, warnings=warnings)


def run_golden_test_set(
    golden: dict,
    version_old: str,
    version_new: str,
    *,
    api_key: Optional[str] = None,
    analyze_fn: Optional[Callable] = None,
    on_not_loadable: Optional[Callable] = None,
    root: Path = ROOT,
) -> dict:
    """Wertet das Golden-Test-Set aus (Logik 1:1 aus der Oberflaeche, keine neuen Kriterien).

    Nur Ladefehler eines Referenzdokuments machen einen Fall "nicht ladbar" (Aufruf von
    `on_not_loadable(case, error)` sofort, der Lauf geht weiter). Ein Fehler der Analyse bricht
    den Lauf ab. Gezaehlt werden die rohen Vorschlaege der Analyse, nicht die validierten.
    analyze_fn: nur fuer Tests, ersetzt `analyze_avb_agentic`.

    Rueckgabe: {"results": [...], "not_loadable": [{"case", "error"}],
    "summary": {"passed", "evaluated", "not_loadable", "total_cost_usd", "total_seconds"}}
    """
    fn = analyze_fn or analyze_avb_agentic
    results, not_loadable = [], []
    for case in golden["cases"]:
        path = Path(root) / case["file_path"]
        try:
            if path.suffix.lower() == ".docx":
                with open(path, "rb") as f:
                    text = extract_docx_text(f)
            else:
                from pypdf import PdfReader
                reader = PdfReader(str(path))
                text = "\n".join(p.extract_text() or "" for p in reader.pages)
        except Exception as e:
            error = str(e)
            not_loadable.append({"case": case, "error": error})
            if on_not_loadable:
                on_not_loadable(case, error)
            continue

        response = fn(text, version_old, version_new, api_key=api_key)
        updates = response["updates"]
        coverage = check_coverage(text, updates, version_old, version_new)

        n_updates = len(updates)
        passed = True
        reasons = []
        if "expected_min_updates" in case and n_updates < case["expected_min_updates"]:
            passed = False
            reasons.append(f"erwartet mind. {case['expected_min_updates']} Vorschläge, bekam {n_updates}")
        if "expected_max_updates" in case and n_updates > case["expected_max_updates"]:
            passed = False
            reasons.append(f"erwartet max. {case['expected_max_updates']} Vorschläge, bekam {n_updates}")
        if case.get("expected_flagged_topics_any_of"):
            found_topics = set()
            for u in updates:
                found_topics.update(u.get("related_general_provisions", []))
            if not (found_topics & set(case["expected_flagged_topics_any_of"])):
                passed = False
                reasons.append("keines der erwarteten Themen wurde referenziert")
        if coverage.factual_errors:
            passed = False
            reasons.append(f"{len(coverage.factual_errors)} Faktenwidersprüche")

        results.append({
            "case": case, "n_updates": n_updates, "coverage": coverage,
            "usage": response.get("usage", {}), "passed": passed, "reasons": reasons,
        })

    return {
        "results": results,
        "not_loadable": not_loadable,
        "summary": {
            "passed": sum(1 for r in results if r["passed"]),
            "evaluated": len(results),
            "not_loadable": len(not_loadable),
            "total_cost_usd": sum(r["usage"].get("estimated_cost_usd", 0) for r in results),
            "total_seconds": sum(r["usage"].get("elapsed_seconds", 0) for r in results),
        },
    }
