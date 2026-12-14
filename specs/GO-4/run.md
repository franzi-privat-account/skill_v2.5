# Lauf GO-4

## Modus
- Risk-Router: express (keine Gründe)
- Mensch hat beim Aufruf mit `--standard` hochgestuft (Umbau des Pipeline-Kerns, Analyse gegen den Code gewünscht)

## Hinweise
- Jira nicht verbunden: Ticket-Text kam beim Aufruf, Assignee nicht geprüft
- Frei-Check: kein Branch `feature/GO-4-*`, kein offener PR (REST-Fallback, GraphQL in Cloud-Sitzung gesperrt)

## Tasks
| Task | Testname | Rot gesehen | Grün gesehen | Commit |
|---|---|---|---|---|
| 1 Katalog-Abschnitt SVC | kein Test (Doku-Task) | n/a (kein Test im Plan) | n/a; Gesamtsuite 202 passed, 3 xfailed | (Hash siehe git log, Commit "GO-4: Task 1 Katalog-Abschnitt SVC [AC-SVC-01..06]") |
| 2 Service-Grundgerüst | test_ac_svc_02_read_document_returns_text_and_bytes, test_ac_svc_02_analysis_returns_proposals_marked_valid_or_rejected, test_ac_svc_02_invented_quote_is_rejected, test_ac_svc_02_requirements_block_passed_to_analysis_only_with_requirements, test_ac_svc_02_requirement_sources_none_treated_as_empty, test_ac_svc_02_split_proposals_sorts_valid_by_clause_and_keeps_rejected, test_ac_svc_02_validation_logged_as_before_and_api_key_not_logged, test_ac_svc_02_default_analysis_function_is_resolved_at_call_time (Zusatz) | ja: Collection-Fehler `ImportError: cannot import name 'service' from 'goae'` (Modul fehlt). Nach Anlegen des Moduls zwei Tests kurz rot wegen falscher Testdaten (dict statt `Requirement`), im Test korrigiert, Assertions unverändert | ja: tests/test_service.py 8 passed; Gesamtsuite 213 passed, 3 xfailed | (Hash siehe git log, Commit "GO-4: Task 2 Service-Grundgerüst [AC-SVC-02]") |
| 3 Charakterisierung Analyseweg | test_ac_svc_05_smoke_upload_and_analysis_show_results_and_log, test_ac_svc_05_smoke_failing_analysis_shows_api_error | n/a (Charakterisierung, gegen unverändertes app.py von Anfang an grün). Gegenprobe rot: Kennzahl "Validiert" 1 auf 2, "Verworfen" 1 auf 0, Block "VG-01" auf "VG-99", Log-Ereignis "validation" auf "validationX", Meldung "Fehler beim API-Call" auf "... X": jeweils Test rot, danach zurückgesetzt (Datei per cmp identisch) | ja: tests/test_architecture.py 2 passed; Gesamtsuite 215 passed, 3 xfailed (ca. 3 s) | (Hash siehe git log, Commit "GO-4: Task 3 Charakterisierung Analyseweg [AC-SVC-05]") |
| 4 Charakterisierung Ergebnis, Export, Golden | test_ac_svc_05_smoke_avb_tab_renders_results_and_downloads, test_ac_svc_05_smoke_protocol_failure_keeps_three_downloads, test_ac_svc_05_smoke_golden_expander_reports_unloadable_case | n/a (Charakterisierung, gegen unverändertes app.py von Anfang an grün). Gegenprobe rot: Kennzahl "Validiert" 1 auf 2, "Vorgaben angewendet" "1 / 2" auf "2 / 2", Warnung "nicht adressiert" auf "... X", Key dl_protocol_ auf dl_protocolX_, Erfolgsmeldung "Änderung(en) wurden" auf "... X", Fehler "Stiltreuer Export fehlgeschlagen" auf "... X", "Bestanden" "0 / 0" auf "1 / 1", Teilstring "nicht laden" auf "nicht ladenX": jeweils genau ein Test rot, danach zurückgesetzt (Datei per cmp identisch) | ja: tests/test_architecture.py 5 passed; Gesamtsuite siehe Lauf unten (218 passed, 3 xfailed) | (Hash siehe git log, Commit "GO-4: Task 4 Charakterisierung Ergebnis, Export, Golden [AC-SVC-05]") |
| 5 Prüfungen | test_ac_svc_03_coverage_reports_mentioned_but_unaddressed_codes, test_ac_svc_03_requirement_check_reports_used_and_conflicting, test_ac_svc_03_requirement_check_counts_only_valid_proposals_in_clause_order, test_ac_svc_03_no_requirement_check_without_requirements, test_ac_svc_03_versions_are_required_parameters (Zusatz) | ja: 5 failed, `AttributeError: module 'goae.service' has no attribute 'check_document'` | ja: tests/test_service.py 13 passed; Gesamtsuite 223 passed, 3 xfailed | (Hash siehe git log, Commit "GO-4: Task 5 check_document [AC-SVC-03]") |
| 6 Export | test_ac_svc_04_export_creates_three_word_files_and_protocol, test_ac_svc_04_only_selected_proposals_are_exported, test_ac_svc_04_protocol_contains_clause_reference_and_edited_text, test_ac_svc_04_protocol_lists_active_requirements_and_gaps, test_ac_svc_04_protocol_failure_keeps_three_word_files | ja: 5 failed (`service.export_document` bzw. `build_change_protocol_docx` fehlen) | ja: tests/test_service.py 18 passed; Gesamtsuite 228 passed, 3 xfailed | (Hash siehe git log, Commit "GO-4: Task 6 export_document [AC-SVC-04]") |
| 7 Lauf ohne Streamlit | test_ac_svc_01_service_runs_analysis_check_export_without_streamlit, test_ac_svc_01_counter_probe_ui_module_needs_streamlit (Gegenprobe als Dauertest, Zusatz) | Absicherung, lief nach Task 2, 5, 6 sofort grün. Rot per Gegenprobe laut Plan: Das Skript importierte probeweise `goae.ui.llm_log_view`, Test rot mit `ModuleNotFoundError: import of streamlit halted; None in sys.modules`. Probe danach entfernt (Datei per cmp identisch). | ja: tests/test_service.py 20 passed; Gesamtsuite 230 passed, 3 xfailed. Der Test ersetzt den Feature-Test nicht (A17: nur synthetisches .docx, kein Beispiel-AVB). | (Hash siehe git log, Commit "GO-4: Task 7 Service ohne Streamlit [AC-SVC-01]") |

## Build-Freigabe
- 14.12.2026, Franziska Hirzinger (Intent Owner) im Chat: "Build released"
- Größe: Plan mit 10 Tasks / ca. 12,25 h ohne Schnitt freigegeben (über M laut DoR; A18 bleibt als Hinweis im PR)
- Toter Code beim Analysestart bleibt (Standard des Plans, keine abweichende Entscheidung)

## Start
- Branch: `feature/GO-4-avb-pipeline-service-schicht` (von `main` nach Merge von PR #1)
- GitHub-Issue: #2 · Draft-PR: #3 (beide über REST, GraphQL in Cloud-Sitzung gesperrt)
- Jira (Probebetrieb, nichts geschrieben): würde GO-4 auf "In Progress" setzen, Franziska Hirzinger zuweisen und kommentieren: "Storyflow: Branch feature/GO-4-avb-pipeline-service-schicht, Draft-PR #3, Issue #2"
