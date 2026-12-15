# Plan GO-93

## Ansatz
Ausschließlich neue Unit-Tests in `tests/test_avb_updater.py`, direkt hinter den GO-92-Tests
(`test_ac_prov_01..04`). Sie nutzen die vorhandene Fixture `fresh_provisions_cache` (leerer Cache pro Test),
den Helfer `_write_provisions(path, *topics)` und synthetische Dateien unter `tmp_path` (Pattern "Tests" in
`goae-patterns`). Der Produktionscode (`get_provision_by_topic`, Schlüssel `Path(path).resolve()`,
Eintrag erst nach erfolgreichem `json.load`) bleibt unverändert. Weil das Verhalten schon umgesetzt ist,
wird "rot gesehen" pro AC durch eine temporäre Mutation am Produktionscode belegt, die danach vollständig
zurückgesetzt wird. Die Mutationen sind kein Produktionsänderung und landen nicht im Diff.

## Tasks
| # | Task | AC-IDs | Dateien | Aufwand |
|---|---|---|---|---|
| 1 | Test `test_ac_prov_05_same_filename_in_different_dirs_kept_apart` schreiben: `tmp_path/"a"/"provisions.json"` mit "Thema A", `tmp_path/"b"/"provisions.json"` mit "Thema B" (Ordner per `mkdir()`). Assert: jede Datei liefert ihr eigenes Thema, Kreuzabfrage liefert `None`, `len(up._GENERAL_PROVISIONS_CACHE) == 2`. Test laufen lassen (grün erwartet). | AC-PROV-05 | `tests/test_avb_updater.py` | < 0,5 h |
| 2 | Mutation 05: in `get_provision_by_topic` `key = Path(path).resolve()` → `key = Path(path).name`. Nur den neuen Test laufen lassen, Fehlschlag notieren (zweite Datei liefert Einträge der ersten, Cache hat 1 Eintrag). Mutation zurücksetzen (siehe "Mutationsprotokoll"). | AC-PROV-05 | `src/goae/avb/avb_updater.py` (nur temporär) | < 0,25 h |
| 3 | Test `test_ac_prov_06_missing_file_not_cached_and_loaded_later` schreiben: Pfad `tmp_path/"provisions.json"` (nicht angelegt). `pytest.raises(FileNotFoundError)` um `up.get_provision_by_topic("Thema A", path)`; danach `up._GENERAL_PROVISIONS_CACHE == {}`. Dann `_write_provisions(path, "Thema A")`, nächster Aufruf liefert `new_reference == "neu Thema A"`, Cache hat 1 Eintrag. | AC-PROV-06 | `tests/test_avb_updater.py` | < 0,5 h |
| 4 | Mutation 06: vor dem `with open(...)` einen Eintrag anlegen (`_GENERAL_PROVISIONS_CACHE[key] = {}`, `json.load` danach per `.update(...)` bzw. Zuweisung). Neuer Test muss rot werden (Cache nach Fehler nicht leer bzw. späterer Aufruf liefert `None`). Zurücksetzen. | AC-PROV-06 | `src/goae/avb/avb_updater.py` (nur temporär) | < 0,25 h |
| 5 | Test `test_ac_prov_07_symlink_and_target_share_one_cache_entry` schreiben: `target = tmp_path/"provisions.json"` mit "Thema A", "Thema B"; `link = tmp_path/"link.json"`; `link.symlink_to(target)` in `try`, bei `(OSError, NotImplementedError)` `pytest.skip("Symlinks hier nicht anlegbar (z. B. Windows ohne Rechte): <Fehler>")`. Erster Aufruf direkt über `target`, dann `target` mit anderem Inhalt überschreiben (`_write_provisions(target, "Thema X")`), Aufruf über `link` für "Thema A" muss den ursprünglichen Eintrag liefern (= nicht neu gelesen), `len(up._GENERAL_PROVISIONS_CACHE) == 1`. | AC-PROV-07 | `tests/test_avb_updater.py` | < 0,5 h |
| 6 | Mutation 07: `key = Path(path).resolve()` → `key = Path(os.path.abspath(path))` (ggf. `import os` temporär). Neuer Test muss rot werden (Link wird neu gelesen, "Thema A" fehlt bzw. 2 Cache-Einträge). Zurücksetzen. | AC-PROV-07 | `src/goae/avb/avb_updater.py` (nur temporär) | < 0,25 h |
| 7 | Abschluss: Produktionsdatei nachweislich unverändert, volle Suite `python -m pytest -q` grün (bisher 302 passed und 1 `xfail`, danach 305 passed und 1 `xfail`), Mutationsprotokoll (Mutation, Testname, Fehlermeldung kurz, Rücksetzung geprüft) in die PR-Nachweise. | AC-PROV-05, AC-PROV-06, AC-PROV-07 | `tests/test_avb_updater.py` | < 0,5 h |

### Mutationsprotokoll (für Tasks 2, 4, 6)
1. Vor jeder Mutation: Produktionsdatei ist sauber (`git diff --quiet -- src/goae/avb/avb_updater.py`).
2. Mutation anwenden, nur den betroffenen Test laufen lassen
   (`python -m pytest -q tests/test_avb_updater.py -k ac_prov_0X`), Fehlschlag festhalten.
3. Zurücksetzen mit `git checkout -- src/goae/avb/avb_updater.py`, danach erneut
   `git diff --quiet -- src/goae/avb/avb_updater.py` (muss leer sein) und Test wieder grün.
4. Immer nur eine Mutation gleichzeitig. Keine Mutation wird committet oder in den PR übernommen.
5. Wird ein neuer Test **ohne** Mutation rot, ist das ein echter Fehler: anhalten und den Menschen fragen
   (Nicht-Ziel der Spec), nicht den Produktionscode ändern und nicht den Test anpassen.

## Testplan
| AC-ID | Testname | Art (unit / integration / feature / eval) |
|---|---|---|
| AC-PROV-05 | test_ac_prov_05_same_filename_in_different_dirs_kept_apart | unit |
| AC-PROV-06 | test_ac_prov_06_missing_file_not_cached_and_loaded_later | unit |
| AC-PROV-07 | test_ac_prov_07_symlink_and_target_share_one_cache_entry | unit (Skip mit Begründung, wenn Symlinks nicht anlegbar) |

### Pflicht-Testarten dieser Story
- [x] Unit-Tests pro AC-ID
- [ ] Integrationstest (Pflicht, wenn mehrere Module oder externe Schnittstellen betroffen sind) – nicht nötig, nur eine Funktion in einem Modul, nur Tests geändert
- [ ] Standard-Feature-Test des Projekts bleibt grün (`feature_test_command`) – **nicht konfiguriert** (`feature_test_command = ""`, `feature_test_required = false` in `storyflow.toml`); kann nicht als grün nachgewiesen werden
- [ ] Feature-Test erweitert (Pflicht, wenn sich der Hauptablauf für Nutzer ändert) – nicht betroffen, Hauptablauf unverändert
- [ ] Eval gegen Golden Set (Pflicht bei Änderungen an Prompts, Modell oder Pipeline) – nicht betroffen, keine Prompt-/Pipeline-Änderung

Hinweis Gate: `lint_command` ist in `storyflow.toml` ebenfalls leer (kein Linter eingerichtet); Lint kann im Gate nicht als grün belegt werden.

## Risiken und Annahmen
- **Git:** Das Verzeichnis ist ein Git-Arbeitsverzeichnis (geprüft mit `git rev-parse`); Rücksetzung per `git checkout --` ist möglich.
- **Annahme (Branch):** Auftrag nennt Branch `main`. Laut Constitution nie auf `main` committen; der Bauschritt
  braucht einen Feature-Branch (z. B. `feature/GO-93-...`). Dieser Plan committet nichts.
- **Annahme:** AC-PROV-05..07 stehen nur in der Spec, nicht im Szenarienkatalog (laut Spec). Das AC-ID-Gate muss die
  Spec als Quelle akzeptieren.
- **Annahme:** Tests greifen auf `up._GENERAL_PROVISIONS_CACHE` zu wie `test_ac_prov_04`; das funktioniert, weil
  `fresh_provisions_cache` das Modulattribut per `monkeypatch.setattr` ersetzt und die Funktion den Namen zur
  Laufzeit global nachschlägt.
- **Risiko AC-PROV-07, Plattform:** Unter Windows ohne Entwickler-Modus/Admin-Rechte wird der Test übersprungen; dort ist
  AC-PROV-07 dann nur auf Linux/macOS (z. B. CI) belegt. Im PR erwähnen.
- **Risiko AC-PROV-07, Nachweis "nur einmal gelesen":** Belegt durch Überschreiben des Ziels nach dem ersten Lesen
  (veralteter Inhalt beweist Cache-Treffer). Bewusst nicht durch Löschen des Ziels, weil `resolve()` bei
  hängenden Symlinks plattformabhängig ist. `tmp_path` kann selbst unter einem Symlink liegen (macOS `/var` →
  `/private/var`); `resolve()` behandelt beide Aufrufe gleich, daher unkritisch.
- **Risiko Mutation 05:** `test_ac_prov_01` nutzt verschiedene Dateinamen und fängt die `.name`-Mutation nicht; genau
  diese Lücke schließt AC-PROV-05 (gleiche Namen in zwei Ordnern zwingend).
- **Risiko Mutation 06:** Je nach Ausführung der Mutation scheitert entweder die Assertion "Cache leer" oder der spätere
  Aufruf (liefert `None`). Beides zählt als rot gesehen; der Test prüft beide Bedingungen.
- Keine Kundendaten, nur synthetische Mini-JSONs; Datenschutz-Checkliste nicht ausgelöst (Spec: keine Häkchen).
- Keine offene Confluence-Entscheidung betroffen.

## Plan-Review (nur Standard)
- entfällt (Express-Modus)

## Analyse (nur Standard)
- entfällt (Express-Modus)
