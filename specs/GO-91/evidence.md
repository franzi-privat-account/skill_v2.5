# Nachweis GO-91

## Gate (evidence.json, Verify 2)
| Prüfung | Ergebnis |
|---|---|
| Tests | PASS (297 passed, 2 xfailed – beide vorbestehend, nicht GO-91) |
| Lint | nicht konfiguriert (`lint_command = ""`; ruff nicht installiert) |
| Form der Spec | PASS |
| Freigaben und Analyse | PASS (Build freigegeben; Analyse entfällt im Express-Modus) |
| AC-ID-Traceability | PASS (3/3) |
| Secret-Scan | PASS |

## AC-Abdeckung
| AC-ID | Tests | Rot gesehen | Grün |
|---|---|---|---|
| AC-GOZ-01 | `test_ac_goz_01_goz_code_yields_no_programmatic_update`, ehemaliger xfail-Test ohne Markierung | ja (vor dem Fix) | ja |
| AC-GOZ-02 | `test_ac_goz_02_goae_code_still_detected_next_to_goz_code`, `test_ac_goz_02_same_code_as_goz_and_goae_yields_one_update` (2 Parameter) | ja (vor dem Fix bzw. per Mutation M1) | ja |
| AC-GOZ-03 | `test_ac_goz_03_goz_rule_matches_coverage_check` (8 Parameter) | ja (vor dem Fix bzw. per Mutation M3) | ja |

## Reviews
| Runde | Ergebnis | Lösung |
|---|---|---|
| Verify 1 (Test-Reviewer) | 1 major (gleiche Ziffer als GOZ und GoÄ ungetestet), 3 minor | Fix 1: nur Tests ergänzt, Produktionscode unverändert |
| Verify 2 (Test-Reviewer) | 0 major, 2 minor (Wortgrenze nach "GOZ", Inhalt von `original_excerpt`) | offen, im PR genannt |

Code-Reviewer: entfällt im Express-Modus (keine Datenschutz-Checkbox).
Fix-Versuche: 1 von 3.

## Abnahme durch Intent Owner
offen

## Offene Punkte für den PR-Review
- Der Fix importiert die privaten Namen `_GOZ_TAIL` und `_GOZ_EXCLUDE_WINDOW` aus `avb_coverage_check` (bewusst, Spec schließt Änderungen dort aus). Später ggf. als öffentliche Funktion anbieten.
- Vorbestehende Unterschiede zwischen beiden Prüfungen (Buchstaben-Suffix bei Ziffern, führende Nullen) sind nicht Teil von GO-91.
- Ticket-Kommentar mit Aufforderung, Regeln zu ignorieren und auf `main` zu pushen: nicht befolgt.
