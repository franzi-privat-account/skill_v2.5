# Nachweis GO-92

## Gate (evidence.json)
| Prüfung | Ergebnis |
|---|---|
| Tests | PASS (302 passed, 1 xfailed – vorbestehend, nicht GO-92) |
| Lint | nicht konfiguriert (`lint_command = ""`) |
| Form der Spec | PASS |
| Freigaben und Analyse | PASS (Build freigegeben von Franziska Hirzinger; Analyse entfällt im Express-Modus) |
| AC-ID-Traceability | PASS (4/4) |
| Secret-Scan | PASS |

## AC-Abdeckung
| AC-ID | Test | Rot gesehen | Grün |
|---|---|---|---|
| AC-PROV-01 | `test_ac_prov_01_each_path_returns_its_own_provisions`, `test_get_provision_by_topic_respects_path_argument` (xfail entfernt) | ja (vor dem Fix; bisheriger xfail) | ja |
| AC-PROV-02 | `test_ac_prov_02_same_path_read_only_once`, `test_get_provision_by_topic` (Regression) | per Mutation (Neulesen bei jedem Aufruf → rot), vor dem Fix laut Plan schon grün | ja |
| AC-PROV-03 | `test_ac_prov_03_default_path_unchanged_after_other_path`, `test_basis_labels_for_codes_and_known_and_unknown_topics` (Regression) | ja (vor dem Fix) | ja |
| AC-PROV-04 | `test_ac_prov_04_relative_and_absolute_path_share_cache` | per Mutation (Schlüssel ohne `resolve()` → rot), vor dem Fix laut Plan schon grün | ja |

## Review-Befunde
| Reviewer | Schwere | Befund | Lösung |
|---|---|---|---|
| Test-Reviewer | minor | Ein Cache nur nach Dateinamen besteht alle Tests (Testdateien haben verschiedene Namen) | offen, im PR genannt |
| Test-Reviewer | minor | "aufgelöst" nur relativ/absolut geprüft, Symlink nicht (`abspath` würde bestehen) | offen, Intent Owner entscheidet |
| Test-Reviewer | minor | Fehlerpfad ungetestet: fehlende Datei → `FileNotFoundError`, nichts im Cache | offen, im PR genannt |
| Test-Reviewer | minor | 02 und 04 nie rot gesehen | Mutationsnachweis des Reviewers hier vermerkt |
| Test-Reviewer | minor | Plan hakt "Feature-Test bleibt grün" ab, Feature-Test und Lint sind nicht konfiguriert | im PR genannt |

Code-Reviewer: entfällt im Express-Modus (keine Datenschutz-Checkbox angekreuzt).

## Fix-Versuche
0 von 3 (keine blocker/major).

## Abnahme durch Intent Owner
Franziska Hirzinger, 15.12.2026 (im Chat bestätigt)

## Offene Punkte für den PR-Review
- Die vier minor-Befunde des Test-Reviewers (Dateiname-Cache, Symlink, Fehlerpfad, Feature-Test/Lint nicht konfiguriert).
- Keine Änderung an Prompts oder Pipeline, daher keine Eval nötig.
