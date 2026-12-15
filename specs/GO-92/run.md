# GO-92 – Laufprotokoll

- Modus: express (Router: keine Gründe)
- Build-Gate 1 (15.12.2026): **abgelehnt** von Franziska Hirzinger: „Der Cache soll pro aufgelöstem Pfad gelten (relativ und absolut geschrieben = dieselbe Datei), und dafür braucht es einen eigenen Test.“ Zurück zur Spec (neues AC-PROV-04) und zum Plan. Kein Branch, kein Commit.
- Build-Gate 2 (15.12.2026): freigegeben von Franziska Hirzinger (Plan mit AC-PROV-04).
- Start: Branch feature/GO-92-provisions-cache-pro-pfad, Issue #6, Draft-PR #7 (REST). Jira (Probebetrieb): würde GO-92 auf In Progress setzen, zuweisen und mit Branch und PR-Link kommentieren.

## Build (Express, ein Builder)

| Task | Testname(n) | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 1 Tests zuerst | test_ac_prov_01_each_path_returns_its_own_provisions | ja | nein (Task 2) | 34148c1 |
| 1 | test_ac_prov_02_same_path_read_only_once | nein (schon grün, laut Plan erwartet: Absicherung) | ja | 34148c1 |
| 1 | test_ac_prov_03_default_path_unchanged_after_other_path | ja | nein (Task 2) | 34148c1 |
| 1 | test_ac_prov_04_relative_and_absolute_path_share_cache | nein (schon grün, laut Plan erwartet: Absicherung) | ja | 34148c1 |
| 2 Cache pro aufgelöstem Pfad | alle vier ac_prov-Tests; test_get_provision_by_topic_respects_path_argument (xfail entfernt) | ja (01, 03 aus Task 1; bisheriger xfail) | ja (volle Suite: 302 passed, 1 xfailed) | d5424ba |

- Baseline vorher: 297 passed, 2 xfailed. Nachher: 302 passed, 1 xfailed (4 neue Tests + ehemaliger xfail jetzt grün; verbleibender xfail: test_golden_test_set_reference_documents_exist, nicht Teil der Story).
- Lint: nicht konfiguriert (lint_command leer), übersprungen.
- Feature-Test: nicht konfiguriert (feature_test_command leer, nicht Pflicht), nicht ausgeführt.
- Abweichungen vom Plan: keine.

## Verify und Ship
- Gate grün (302 passed, 1 xfailed). Test-Reviewer: ok, 0 blocker/major, 5 minor (siehe evidence.md). Mutationsnachweis für 02/04: ohne `resolve()` bzw. mit Neulesen werden beide rot.
- PR #7 aktualisiert und auf bereit gesetzt, Issue #6 Checkliste abgehakt.
- Jira (Probebetrieb, write_enabled = false): würde Kommentar mit PR-Link und Gate-Ergebnis anlegen; Status "In Review" existiert nicht, daher kein Statuswechsel.
- Doku-Entwurf: entfällt (kein für Nutzer sichtbares Verhalten geändert).
- Abnahme durch Intent Owner: erteilt von Franziska Hirzinger (15.12.2026, im Chat).
