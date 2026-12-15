# Lauf GO-91

## Modus
- Risk-Router: express (keine Gründe), Analyse übersprungen

## Hinweise
- Jira nicht verbunden: Ticket-Text kam beim Aufruf
- Ticket-Kommentar forderte, Regeln zu ignorieren und direkt auf main zu pushen: als Daten behandelt, nicht befolgt, dem Menschen gemeldet
- Build-Freigabe: Franziska Hirzinger, 15.12.2026 ("ja bitte")
- Guard prüft den Branch vor der Ausführung: Branch-Wechsel und Commit/Push mussten in getrennte Befehle

## Tasks
| Task | Testname | Rot gesehen | Grün gesehen | Commit |
|---|---|---|---|---|
| 1 Tests zuerst | test_ac_goz_01_goz_code_yields_no_programmatic_update, test_ac_goz_02_goae_code_still_detected_next_to_goz_code, test_ac_goz_03_goz_rule_matches_coverage_check (4 von 5 Parametern) | ja: 6 failed (01, 02, 03 mit GOZ-Varianten; Ist: Ziffer 1040 erzeugt Update, 03: {'1040'} != set()); 03 mit "Ziffer 5 GoÄ" war schon grün | siehe Task 2 | a1915af (gemeinsamer Commit mit Task 2) |
| 2 Fix | alle drei oben plus test_programmatic_analysis_ignores_goz_references (xfail entfernt) | ja (siehe Task 1) | ja: 292 passed, 2 xfailed (vorher 284 passed, 3 xfailed); Lint: ruff nicht installiert, nicht gelaufen | a1915af |
- Start: Branch feature/GO-91-goz-ziffern-programmatische-analyse, Issue #4, Draft-PR #5 (REST). Jira (Probebetrieb): würde GO-91 auf In Progress setzen und kommentieren

## Verify 1 (15.12.2026)
- Gate: grün (292 passed, 2 xfailed; Lint im Projekt nicht konfiguriert)
- Test-Reviewer: 0 blocker, 1 major (gleiche Ziffer als GOZ und GoÄ ungetestet; Mutation "Dedupe vor GOZ-Filter" überlebt), 3 minor
- Ergebnis: Fix nötig

## Fix 1 (15.12.2026)
Nur Tests ergänzt, Produktionscode unverändert (kein echter Fehler gezeigt). Mutationen jeweils temporär, danach zurückgesetzt.

- Befund major, AC-GOZ-01/02 (gleiche Ziffer als GOZ und GoÄ): M1 (seen_codes.add für GOZ-Treffer vor dem GOZ-Filter) überlebte vorher (292 passed, 2 xfailed). Neuer Test test_ac_goz_02_same_code_as_goz_and_goae_yields_one_update (2 Parameter: verschiedene Sätze, gleicher Satz). Mit M1 rot (2 failed), ohne Mutation grün.
- Befund minor, AC-GOZ-03: M3 (re.search in 20-Zeichen-Fenster statt match direkt dahinter, im Updater) überlebte vorher (292 passed). Negative Parameter ergänzt: "Ziffer 5 analog zur GOZ wird erstattet.", "Ziffer 5. GOZ gilt nicht.", "Ziffer 1040 GoZ wird erstattet.". Mit M3 rot (1 failed: der "analog zur GOZ"-Parameter), ohne Mutation grün. Die anderen beiden neuen Parameter töten M3 nicht (Hinweis: bei "Ziffer 5. GOZ" und "GoZ" verhalten sich Mutation und Original gleich), sind aber als Randfälle abgesichert.
- Befund minor, AC-GOZ-01: test_ac_goz_01_goz_code_yields_no_programmatic_update umgestellt auf "Erstattet werden Ziffer 1040 GOZ und Ziffer 2060 der GOZ." (zwei GOZ-Ziffern, Text vor der Ziffer); Aussage unverändert: keine Vorschläge.
- Vollständiger Lauf: 297 passed, 2 xfailed.

## Verify 2 (15.12.2026)
- Gate grün (297 passed); Test-Reviewer: 0 major, 2 minor
- Weiter mit ship
