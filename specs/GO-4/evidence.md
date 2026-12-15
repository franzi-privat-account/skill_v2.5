# Nachweis GO-4

## Gate (evidence.json, Verify 3)
| Prüfung | Ergebnis |
|---|---|
| Tests | PASS (284 passed, 3 xfailed – die 3 xfails sind vorbestehend, nicht aus GO-4) |
| Lint | nicht konfiguriert (`lint_command = ""`) |
| Feature-Test | nicht konfiguriert (`feature_test_command = ""`) |
| Freigaben und Analyse | PASS (Spec reviewed, Build freigegeben, Analyse abgeschlossen, kein offener kritischer Befund) |
| AC-ID-Traceability | PASS (6/6) |
| Secret-Scan | PASS |

## AC-Abdeckung
| AC-ID | Tests | Art | Rot gesehen | Grün |
|---|---|---|---|---|
| AC-SVC-01 | 3 (Subprozess ohne Streamlit, Gegenprobe UI-Modul, AST-Check) | Integration/statisch | ja (Gegenprobe) | ja |
| AC-SVC-02 | 13 (`tests/test_service.py`) | Unit | ja | ja |
| AC-SVC-03 | 6 | Unit | ja | ja |
| AC-SVC-04 | 11 | Unit/Integration (python-docx) | ja | ja |
| AC-SVC-05 | 28 (Allowlist, öffentliche Service-Namen, transitive Prüfung, 13 AppTest-Rauchtests) | Architektur/UI-Rauchtest | ja (Rot bzw. Gegenprobe/Mutation) | ja |
| AC-SVC-06 | 14 | Unit | ja | ja |

Einzelnachweise pro Task und Fix: `specs/GO-4/run.md`.

## Review-Befunde
| Runde | Reviewer | Ergebnis | Lösung |
|---|---|---|---|
| Verify 1 | Code | 0 major, 7 minor | in Fix 1 (Protokollfehler ohne Text, Versionen Pflicht, Aufräumen) |
| Verify 1 | Test | 3 major, 9 minor | Fix 1: Umgehung über Re-Exporte (Allowlist öffentlicher Service-Namen, `__all__`), markiert vs. bereinigt unterscheidbar, Download-Bytes im Rauchtest |
| Verify 2 | Code | 0 major, 6 minor | als bewusste Abweichungen in Ausnahmepfaden im PR genannt |
| Verify 2 | Test | 1 major, 6 minor | Fix 2: Argumente der Export-Nahtstelle im Rauchtest geprüft; Analyse-Nahtstelle, Anzeige, Sortierung, transitive Umgehung |
| Verify 3 | Code | 0 major, 5 minor | offen (Lesbarkeit/Robustheit der Tests) |
| Verify 3 | Test | 0 major, 5 minor | offen, siehe unten |

## Fix-Versuche
2 von 3. Fix 1 behob 3 major (nur Tests und kleine Code-Korrekturen), Fix 2 behob 1 major (nur Tests, kein Produktionscode).

## Datenschutz-Checkliste (Code-Reviewer, Runde 2 und 3)
- Keine Dokumentinhalte in Logs/Telemetrie/Exceptions: durch GO-4 nicht verschlechtert. Vorbestehend: `logs/llm_calls.jsonl` enthält Prompts mit Dokumentinhalten.
- Keine echten Dokumente in Tests: erfüllt (alles synthetisch).
- Daten nur zum freigegebenen Modell-Endpunkt: nicht verschlechtert, kein neuer Netzpfad; Endpunkt bleibt offene Entscheidung "Modellzugang".
- Zugriff nur nach SSO: vorbestehend nicht erfüllt, nicht verschlechtert (kein neuer Zugriffsweg).

## Abnahme durch Intent Owner
Franziska Hirzinger, 15.12.2026 (im Chat: "go-4 passt", nach manuellem Rauchtest)

## Offene Punkte für den PR-Review
- Nicht evaluiert gegen Golden Set (Entscheidung offen, CLAUDE.md).
- Test-Lücke (minor, nah an major): Ergebnisfelder `usage`, `profiler_usage`, `profiled_codes`, `requirement_sources` u. a. nur als Schlüssel geprüft; betroffen wären Kennzahlen "Dauer"/"Aus Cache", 2-Step-Expander, Quelle im Protokoll.
- Weitere minor: Versionsreihenfolge im Protokoll, Vereinigung der Warnungen, `import goae.X` ohne Alias in der transitiven Prüfung, Altcode leere HITL-Texte, Tests an Positionsargumente gebunden.
- Bewusste Abweichungen in Ausnahmepfaden: Protokollfehler ohne Text zeigt den Ausnahmenamen; fehlende Versionen im Ergebnis → KeyError; Fehler im Vorgaben-Block erscheint als "Fehler beim API-Call".
- Akzeptierte Grenze: bewusste Verschleierung (`vars()`, `__globals__`, `sys.modules`) wird vom Architekturtest nicht erkannt.
- Manueller Rauchtest mit echtem API-Key (Checkliste in `plan.md`) steht vor der Abnahme noch aus.
