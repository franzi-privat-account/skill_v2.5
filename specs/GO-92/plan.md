# Plan GO-92

## Ansatz
In `src/goae/avb/avb_updater.py` wird `_GENERAL_PROVISIONS_CACHE` von `Optional[dict] = None` zu
einem Dict `dict[Path, dict] = {}`. Schlüssel ist der aufgelöste Pfad: `key = Path(path).resolve()`.
`get_provision_by_topic` liest die Datei nur, wenn der Schlüssel fehlt, legt das Ergebnis unter dem
Schlüssel ab und sucht dann in diesem Eintrag. Damit gilt der Cache pro Datei, unabhängig davon, ob der
Pfad relativ oder absolut geschrieben wurde (AC-PROV-04). Signatur und Default
`path: Path = GENERAL_PROVISIONS_PATH` bleiben unverändert, damit die Aufrufe ohne Pfad
(`goae_basis_labels` Zeile ~703, `ui/app.py` Zeile ~1116) gleich bleiben. Die Fixture
`fresh_provisions_cache` in `tests/conftest.py` setzt den Cache künftig per `monkeypatch.setattr` auf ein
neues leeres Dict `{}` statt auf `None`. Test-first nach Pattern "Tests" (goae-patterns): synthetische
Kurzdateien unter `tmp_path`, AC-ID im Testnamen.

## Tasks
| # | Task | AC-IDs | Dateien | Aufwand |
|---|---|---|---|---|
| 1 | Tests zuerst: `test_ac_prov_01_…`, `test_ac_prov_02_…`, `test_ac_prov_03_…`, `test_ac_prov_04_…` im Abschnitt "Paragraphen-Referenzdatei" ergänzen (nutzen `fresh_provisions_cache`, `provisions_file`, `tmp_path`, für 04 zusätzlich `monkeypatch.chdir(tmp_path)`); laufen lassen und rot sehen (01 und 03 rot wegen des prozessweiten Caches; 02 und 04 können heute schon grün sein, weil der alte Cache nie neu liest, und dienen als Absicherung gegen den neuen Code). | AC-PROV-01, AC-PROV-02, AC-PROV-03, AC-PROV-04 | tests/test_avb_updater.py | < 1 h |
| 2 | Fix: Cache als Dict pro aufgelöstem Pfad in `avb_updater.py` (Typ `dict[Path, dict]`, Schlüssel `Path(path).resolve()`, Docstring von `get_provision_by_topic` anpassen). Fixture `fresh_provisions_cache` auf `monkeypatch.setattr(avb_updater, "_GENERAL_PROVISIONS_CACHE", {})` umstellen, Docstring anpassen. `@pytest.mark.xfail(strict=True, …)` von `test_get_provision_by_topic_respects_path_argument` entfernen (Test inhaltlich unverändert; mit strict=True würde er sonst als XPASS fehlschlagen). Volle Suite `python -m pytest -q` grün, Lint grün. | AC-PROV-01, AC-PROV-02, AC-PROV-03, AC-PROV-04 | src/goae/avb/avb_updater.py, tests/conftest.py, tests/test_avb_updater.py | < 1 h |

## Testplan
| AC-ID | Testname | Art (unit / integration / feature / eval) |
|---|---|---|
| AC-PROV-01 | test_ac_prov_01_each_path_returns_its_own_provisions (Datei A mit "Thema A", Datei B mit "Thema B"; nacheinander: A findet "Thema A", B findet "Thema B", B findet "Thema A" **nicht**, A findet "Thema B" **nicht**) | unit |
| AC-PROV-01 | test_get_provision_by_topic_respects_path_argument (bestehend, xfail-Markierung entfernt, sonst unverändert) | unit |
| AC-PROV-02 | test_ac_prov_02_same_path_read_only_once (Datei mit "Thema A" und "Thema B"; erster Aufruf "Thema A", danach Datei löschen; zweiter Aufruf "Thema B" mit demselben Pfad liefert den ursprünglichen Eintrag, ohne `FileNotFoundError`) | unit |
| AC-PROV-02 | test_get_provision_by_topic (bestehend, Regression) | unit |
| AC-PROV-03 | test_ac_prov_03_default_path_unchanged_after_other_path (erst Aufruf mit `provisions_file`, dann Aufruf ohne Pfad mit dem ersten Thema aus `GENERAL_PROVISIONS_PATH` → gleicher Eintrag wie in der ausgelieferten Datei; unbekanntes Thema ohne Pfad → `None`) | unit |
| AC-PROV-03 | test_basis_labels_for_codes_and_known_and_unknown_topics (bestehend, Regression über `goae_basis_labels`) | unit |
| AC-PROV-04 | test_ac_prov_04_relative_and_absolute_path_share_cache (`monkeypatch.chdir(tmp_path)`; Datei `provisions.json` mit "Thema A" und "Thema B" in `tmp_path`; erster Aufruf mit relativem `Path("provisions.json")` für "Thema A", danach Datei löschen; zweiter Aufruf mit absolutem `tmp_path / "provisions.json"` für "Thema A" und "Thema B" liefert dieselben Einträge wie aus dem ersten Lesen, ohne `FileNotFoundError` → Datei nur einmal gelesen; zusätzlich `len(up._GENERAL_PROVISIONS_CACHE) == 1`) | unit |

### Pflicht-Testarten dieser Story
- [x] Unit-Tests pro AC-ID
- [ ] Integrationstest (nicht nötig: eine Funktion in einem Modul, keine externe Schnittstelle)
- [x] Standard-Feature-Test des Projekts bleibt grün (`feature_test_command`)
- [ ] Feature-Test erweitert (Hauptablauf für Nutzer ändert sich nicht)
- [ ] Eval gegen Golden Set (nicht nötig: keine Änderung an Prompts, Modell oder KI-Pipeline)

## Risiken und Annahmen
- Fixture: `fresh_provisions_cache` wird auch von `tests/test_architecture.py` (`smoke_env`) und
  `tests/test_service.py` (`_isolation`) genutzt. Bliebe sie bei `None`, würde der neue Code mit
  `None` als Cache scheitern; deshalb wird sie in Task 2 mitgeändert. `monkeypatch` liefert jedem Test
  ein neues leeres Dict und stellt das Original danach wieder her, Tests bleiben damit isoliert.
- `Path.resolve()` (nicht strikt) funktioniert auch für nicht existierende Dateien; der Fehlerfall
  "Datei fehlt" tritt weiterhin erst beim `open` auf, wie bisher. Relative Pfade werden gegen das
  aktuelle Arbeitsverzeichnis zum Zeitpunkt des Aufrufs aufgelöst; das entspricht dem Verhalten von
  `open`. Symlinks werden mit aufgelöst (z. B. `/tmp` → `/private/tmp` auf macOS), was für AC-PROV-04
  gewünscht ist.
- Annahme: Der Cache wächst nur um die Zahl verschiedener Dateien; im Betrieb ist das eine einzige
  Datei (`GENERAL_PROVISIONS_PATH`). Keine Begrenzung nötig.
- Risiko Nebenläufigkeit (Streamlit-Threads): Zwei gleichzeitige Erstaufrufe könnten die Datei
  zweimal lesen; das Ergebnis ist identisch, Zuweisung an einen Dict-Schlüssel ist unter dem GIL
  atomar. Kein Lock nötig. AC-PROV-02 und AC-PROV-04 werden einfädig geprüft.
- Kein Neuladen bei Dateiänderung (Nicht-Ziel laut Spec); die Tests zu AC-PROV-02/04 machen genau
  dieses Verhalten sichtbar.
- `build_general_provisions_summary` bleibt unverändert (Nicht-Ziel).
- Architekturtest `ALLOWED_AVB_IMPORTS` (tests/test_architecture.py) bleibt unberührt, weil Name und
  Signatur von `get_provision_by_topic` gleich bleiben.
- Annahme (aus Spec): AC-PROV-01 bis 03 stehen nur in der Spec, nicht im Szenarienkatalog;
  Bestätigung beim Build-Gate. AC-PROV-04 stammt vom Intent Owner am Build-Gate (15.12.2026).
- Datenschutz: keine Checkbox betroffen; Referenzdatei ist kein Kundendokument, Testdaten synthetisch,
  kein Logging von Inhalten.

## Änderung nach Build-Gate 1
- Wunsch des Intent Owners (Build-Gate, 15.12.2026): "Der Cache soll pro aufgelöstem Pfad gelten
  (relativ und absolut geschrieben = dieselbe Datei), und dafür braucht es einen eigenen Test."
- Umsetzung im Plan: Cache-Schlüssel ist `Path(path).resolve()` statt `Path(path)`; die frühere
  Annahme "Schlüssel ohne `resolve()`" ist gestrichen. Neue AC-PROV-04 in beiden Tasks und im Testplan
  mit `test_ac_prov_04_relative_and_absolute_path_share_cache`.

## Plan-Review (nur Standard)
- entfällt (Express)

## Analyse (nur Standard)
entfällt (Express)
