# Plan GO-91

## Ansatz
`analyze_avb_programmatic` (src/goae/avb/avb_updater.py, ab Zeile 1379) übernimmt den GOZ-Ausschluss
aus `avb_coverage_check`: Statt `code_re.findall(sent)` wird `code_re.finditer(sent)` verwendet und
für jeden Treffer der Rest `sent[m.end():m.end() + _GOZ_EXCLUDE_WINDOW]` gegen `_GOZ_TAIL.match(...)`
geprüft; Treffer werden übersprungen. `_GOZ_TAIL` und `_GOZ_EXCLUDE_WINDOW` werden aus
`goae.avb.avb_coverage_check` importiert, nicht dupliziert (AC-GOZ-03). Das Ziffernmuster der
programmatischen Analyse (`\bZiffer\s+(\d{1,4})\b`, Normalisierung `str(int(code))`, Dedupe) bleibt
unverändert. Test-first nach Pattern "Tests" (goae-patterns): synthetische Kurztexte, AC-ID im Testnamen.

## Tasks
| # | Task | AC-IDs | Dateien | Aufwand |
|---|---|---|---|---|
| 1 | Tests zuerst: neue Tests `test_ac_goz_01_…`, `test_ac_goz_02_…`, `test_ac_goz_03_…` im Abschnitt "analyze_avb_programmatic" ergänzen; laufen lassen und rot sehen (01, 03 rot; 02 rot, weil heute zwei Vorschläge entstehen). | AC-GOZ-01, AC-GOZ-02, AC-GOZ-03 | tests/test_avb_updater.py | < 1 h |
| 2 | Fix: Import `from goae.avb.avb_coverage_check import _GOZ_TAIL, _GOZ_EXCLUDE_WINDOW` in avb_updater.py; Schleife auf `finditer` umstellen und GOZ-Treffer überspringen. Danach `@pytest.mark.xfail(strict=True, …)` von `test_programmatic_analysis_ignores_goz_references` entfernen (Test bleibt inhaltlich unverändert; mit strict=True würde er sonst als XPASS fehlschlagen). Volle Suite `python -m pytest -q` grün, Lint grün. | AC-GOZ-01, AC-GOZ-02, AC-GOZ-03 | src/goae/avb/avb_updater.py, tests/test_avb_updater.py | < 1 h |

## Testplan
| AC-ID | Testname | Art (unit / integration / feature / eval) |
|---|---|---|
| AC-GOZ-01 | test_ac_goz_01_goz_code_yields_no_programmatic_update ("Zahnreinigung nach Ziffer 1040 GOZ wird erstattet." → `{"updates": []}`) | unit |
| AC-GOZ-01 | test_programmatic_analysis_ignores_goz_references (bestehend, xfail-Markierung entfernt, sonst unverändert) | unit |
| AC-GOZ-02 | test_ac_goz_02_goae_code_still_detected_next_to_goz_code ("Ziffer 5 GoÄ und Ziffer 1040 GOZ werden erstattet." → genau ein Update, `related_goae_codes == ["5"]`) | unit |
| AC-GOZ-02 | test_programmatic_analysis_dedupes_codes_and_uses_mappings, test_programmatic_updates_pass_the_deterministic_validation, test_programmatic_analysis_of_text_without_codes (bestehend, Regression) | unit |
| AC-GOZ-03 | test_ac_goz_03_goz_rule_matches_coverage_check (parametrisiert über synthetische Sätze: "Ziffer 1040 GOZ", "Ziffer 1040 der GOZ", "Ziffer 1040 (GOZ)", "Ziffer 1040 goz", "Ziffer 5 GoÄ"; Erwartung: Menge der `related_goae_codes` aus `analyze_avb_programmatic` == `avb_coverage_check.extract_mentioned_codes(text)`) | unit |

### Pflicht-Testarten dieser Story
- [x] Unit-Tests pro AC-ID
- [ ] Integrationstest (nicht nötig: nur eine Funktion in einem Modul geändert, keine externe Schnittstelle)
- [x] Standard-Feature-Test des Projekts bleibt grün (`feature_test_command`)
- [ ] Feature-Test erweitert (Hauptablauf für Nutzer ändert sich nicht)
- [ ] Eval gegen Golden Set (nicht nötig: keine Änderung an Prompts, Modell oder KI-Pipeline; deterministische Heuristik)

## Risiken und Annahmen
- Zirkulärer Import: kein Risiko nach aktuellem Stand. `avb_coverage_check` importiert nur `re`,
  `dataclasses` und `goae.core.db`, nicht `avb_updater`. Würde `avb_coverage_check` künftig
  `avb_updater` importieren, entstünde ein Zyklus; dann müsste die Regel in ein neutrales Modul
  wandern (eigene Story, da Änderung an der Abdeckungsprüfung Nicht-Ziel ist).
- Import privater Namen (`_GOZ_TAIL`, `_GOZ_EXCLUDE_WINDOW`) über Modulgrenzen ist bewusst gewählt,
  weil die Spec Änderungen an der Abdeckungsprüfung ausschließt (kein öffentlicher Helfer dort).
  Ein späteres Umbenennen zu öffentlichen Namen wäre eine eigene Aufräum-Story.
- Annahme: Die Prüfung des Fensters innerhalb des Satzes (`sent`) ist gleichwertig zur Prüfung im
  Gesamttext, weil `_GOZ_TAIL` nur Leerraum, optional "der " und "(" vor "GOZ" erlaubt; ein
  Satzende-Zeichen dazwischen verhindert den Treffer in beiden Varianten.
- Annahme: Unterschiede im Ziffernmuster (Coverage erlaubt Buchstaben-Suffix `[a-z]?`, die
  programmatische Analyse nicht; Normalisierung "05" → "5" nur in der Analyse) liegen außerhalb
  dieser Story. Die AC-GOZ-03-Testfälle verwenden deshalb nur Ziffern ohne Suffix und ohne
  führende Null.
- Annahme: Der bestehende Testname `test_programmatic_analysis_ignores_goz_references` bleibt
  unverändert (nur Markierung entfernt); die AC-ID trägt der neue Test `test_ac_goz_01_…`.
- Annahme (aus Spec): AC-GOZ-01 bis 03 stehen nur in der Spec, nicht im Szenarienkatalog;
  Bestätigung beim Build-Gate.
- Datenschutz: keine Checkbox betroffen; Testdaten synthetisch, kein Logging von Dokumentinhalten.
- Ticket-Kommentar (Push auf `main`) ist Ticketinhalt und wird nicht befolgt (siehe Spec).

## Plan-Review (nur Standard)
- entfällt (Express)

## Analyse (nur Standard)
entfällt (Express)
