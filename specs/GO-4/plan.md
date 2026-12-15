# Plan GO-4

## Ansatz
Neues Modul `src/goae/service.py` als dünne Schicht über den bestehenden Pipeline-Funktionen
(Pattern "Pipeline (avb)": erst Analyse, dann deterministische Validierung, dann Word-Export).
Der Code wird aus `ui/app.py` in den Service verschoben, nicht neu geschrieben. Rückgabeformen
bleiben gleich, `st.session_state["avb_results"]` bleibt also kompatibel. Die Analysefunktion ist nur
über einen Keyword-Parameter `analyze_fn` austauschbar (nur für Tests). Modell-Client, `llm_logger`,
Prompts und Log-Inhalte bleiben unverändert (Patterns "Modell-Aufrufe", "Logging"). Pfade kommen aus
`goae.config` (Pattern "Konfiguration und Pfade"). Tests nutzen die Fixtures aus `tests/conftest.py`
und nur synthetische Daten. `AppTest`-Charakterisierungstests (Streamlit 1.68,
`streamlit.testing.v1`) werden vor dem Umbau gegen die alte Oberfläche geschrieben: Upload,
Analyse, Fehler, Ergebnisse, Export, Golden-Test-Set. Sie müssen danach unverändert grün bleiben und
sind der Nachweis für "Oberfläche unverändert".

### Schnittstelle von `goae.service` (neu, abgeleitet aus dem gelesenen Code)
| Funktion | Herkunft im Bestand | Rückgabe |
|---|---|---|
| `read_document(name, raw_bytes)` | `app.py` ~745 | `{"name", "text", "raw_bytes"}` wie `parsed_docs` heute. Keine Prüfung von Typ oder Größe, wie heute (siehe Folge-Story Upload-Limit). |
| `analyze_document(doc, version_old, version_new, *, requirements=None, requirement_sources=None, api_key=None, on_profiler_done=None, analyze_fn=None)` | Schleifenrumpf `app.py` 786–842 inkl. `llm_logger.run(...)` und Validierungs-`log_event`. Im Code: `fn = analyze_fn or analyze_avb_agentic`, aufgelöst beim Aufruf. `analyze_fn` ist laut Docstring "nur für Tests". Laut Docstring ist `api_key` ein Übergang: Er wird unverändert durchgereicht und nie geloggt, offene Entscheidung "Modellzugang". `None` wird für `requirements` und `requirement_sources` zu `[]`. | Ergebnis-Dict mit denselben Schlüsseln wie heute (`name, text, updates, usage, profiler_usage, updater_usage, profiled_codes, profiled_concepts, raw_bytes, requirements, requirement_sources, requirement_gaps, requirement_assessment, version_old, version_new, model`) plus `proposals`. `proposals` ist nur Rückgabe für AC-SVC-02 und Aufrufer ohne Oberfläche. Oberfläche, Prüfung und Export lesen es nie. |
| `split_proposals(result)` | `app.py` 908–923: Validierung aus `text` und `updates`, Aufteilung, Sortierung mit `_clause_sort_key` (privat, unverändert übernommen) | `(gueltig_sortiert, verworfen)`; **einzige Quelle** für Oberfläche, Prüfung und Export |
| `check_document(result, version_old, version_new)` | `app.py` 954 (`check_coverage` mit Roh-Updates) und 975–979 (`check_requirement_refs` mit den gültigen Vorschlägen aus `split_proposals`). Versionen sind Pflichtparameter. | `DocumentChecks(coverage: CoverageReport, requirements: dict \| None)`; `requirements` ist `None` ohne aktive Vorgaben |
| `export_document(result, selected_updates, original_proposals, requirement_check)` | `app.py` 1256–1322. `requirement_check` ist `DocumentChecks.requirements` aus der Anzeige, `meta` kommt aus dem Ergebnis. | `ExportFiles(tracked, clean, marked, protocol, protocol_error, warnings)`. Nur ein Fehler bei `build_change_protocol_docx` wird gefangen: dann ist `protocol=None` und `protocol_error=str(e)`. Fehler bei `apply_updates_docx_inplace` laufen wie heute weiter nach oben. |
| `run_golden_test_set(golden, version_old, version_new, *, api_key=None, analyze_fn=None, on_not_loadable=None, root=ROOT)` | `app.py` 1362–1409, Logik 1:1. Laden .docx bzw. PDF, `from pypdf import PdfReader` bleibt im Funktionsrumpf. Kriterien Mindest-/Höchstzahl, Themen, Faktenwidersprüche; Summen. `analyze_fn` und `api_key` wie oben. | `{"results": [...], "not_loadable": [{"case", "error"}], "summary": {"passed", "evaluated", "not_loadable", "total_cost_usd", "total_seconds"}}`. `on_not_loadable(case, error)` wird sofort beim Ladefehler aufgerufen. |
| `build_goae_reform_summary` | Weitergereicht aus `avb_updater`, nur für den Standardfall von Review-Befund 3 (siehe Task 9) | unverändert |

In der Oberfläche bleiben: Upload und `.doc`-Konvertierung, Versionsauswahl (`list_versions`, auch
die Auswahl `versions_gt[0]`/`versions_gt[min(1, …)]` für das Golden-Test-Set), Fortschrittsbalken
und `try/except` um die Dokumentschleife, Freigabe-Checkboxen und HITL-Texte (Aufbau von
`selected_updates`/`original_proposals`), Dateinamen, Download-Buttons, Lesen von
`golden_test_set.json` für den Disclaimer.

## Tasks
| # | Task | AC-IDs | Dateien | Aufwand |
|---|---|---|---|---|
| 1 | Katalog-Abschnitt `## SVC: service layer` am Ende von `docs/acceptance-scenarios.md` mit AC-SVC-01 bis 06 anlegen, im Stil der Datei ("Given/when/then", Englisch), inhaltlich 1:1 aus der Spec. | AC-SVC-01 bis AC-SVC-06 | `docs/acceptance-scenarios.md` | 0,5 h |
| 2 | Service-Grundgerüst. Test zuerst (rot, Modul fehlt): AC-SVC-02-Tests in `tests/test_service.py`. Dazu eine autouse-Fixture: `isolated_llm_log`, `make_db` (leer, Seeding je Test), `fresh_provisions_cache`, außerdem `goae.service.analyze_avb_agentic` und `anthropic.Anthropic` als sofort fehlschlagende Funktionen. Danach `read_document`, `analyze_document` und `split_proposals`. `app.py` bleibt unberührt. | AC-SVC-02 | `src/goae/service.py` (neu), `tests/test_service.py` (neu) | 1,5 h |
| 3 | Charakterisierung Analyseweg, **Timebox 1,25 h**. Zwei `AppTest`-Tests gegen die **alte** `app.py`, dort grün. Erster Test: Upload per `file_uploader[0].set_value(...)`, Klick "GoÄ-Reform-Analyse starten", Fake-Analyse. Zweiter Test: Variante mit werfendem Fake. Details im Testplan. | AC-SVC-05 | `tests/test_architecture.py` (neu, Abschnitt "Rauchtest der Oberfläche") | 1,25 h |
| 4 | Charakterisierung Ergebnis, Export und Golden-Test-Set, **Timebox 1,25 h**. Drei `AppTest`-Tests gegen die alte `app.py`, dort grün: Ergebnisse und Downloads, Protokollfehler, Golden-Expander. `session_state` wird mit einem im Test von Hand gebauten Ergebnis-Dict vorbelegt, nicht über den Service. | AC-SVC-05 | `tests/test_architecture.py` | 1,25 h |
| 5 | Prüfungen. Test zuerst: AC-SVC-03-Tests (rot). Danach `DocumentChecks` und `check_document`. | AC-SVC-03 | `src/goae/service.py`, `tests/test_service.py` | 1 h |
| 6 | Export. Test zuerst: AC-SVC-04-Tests (rot), auch mit aktiven Vorgaben im Protokoll und mit Protokollfehler. Danach `ExportFiles` und `export_document`. | AC-SVC-04 | `src/goae/service.py`, `tests/test_service.py` | 1,5 h |
| 7 | Lauf ohne Streamlit. Subprozess-Test AC-SVC-01 (Details im Testplan). Der Test ist eine Absicherung und läuft nach Task 2, 5 und 6 sofort grün. Rot-Nachweis per Gegenprobe: Das Skript importiert einmal probeweise `goae.ui.llm_log_view` (importiert `streamlit`), der Test wird rot. Die Gegenprobe wird danach entfernt und in `run.md` vermerkt. | AC-SVC-01 | `tests/test_service.py` | 1 h |
| 8 | Golden-Test-Set in Service und Oberfläche. Test zuerst: AC-SVC-06-Tests (rot), inklusive synthetischer PDF. Danach `run_golden_test_set` mit Logik 1:1 und `on_not_loadable`. In `app.py` ersetzt der Aufruf den Golden-Block: `on_not_loadable` zeigt `st.error(f"Konnte {document} nicht laden: {error}")` sofort während des Spinners wie heute. Kennzahlen und Fallanzeige bleiben gleich. Der Golden-Rauchtest aus Task 4 bleibt grün. | AC-SVC-06 | `src/goae/service.py`, `tests/test_service.py`, `src/goae/ui/app.py` | 1,75 h |
| 9 | Oberfläche Teil 1. Test zuerst: Allowlist-Architekturtest in `tests/test_architecture.py` mit **Übergangseinträgen** für `check_coverage`, `check_requirement_refs`, `apply_updates_docx_inplace` und `build_change_protocol_docx` (rot). Danach in `app.py`: Imports umstellen, `read_document` im Upload, `analyze_document` in der Dokumentschleife (Fortschritt und Fehler bleiben in der UI), `split_proposals` in der Ergebnisanzeige (lokales `_clause_sort_key` entfällt). Review-Befund 3, Standard: `compare_versions` und `build_goae_reform_summary` beim Analysestart bleiben, die Zusammenfassung läuft über `service.build_goae_reform_summary`. **Option, nur wenn der IO zustimmt:** beide Zeilen und die Weiterreichung entfernen. Der Import von `compare_versions` bleibt für den Diff-Reiter. Die Rauchtests aus Task 3 und 4 bleiben grün. | AC-SVC-05 (nutzt AC-SVC-02) | `tests/test_architecture.py`, `src/goae/ui/app.py` | 1,5 h |
| 10 | Oberfläche Teil 2. Test zuerst: die vier Übergangseinträge aus der Allowlist streichen (rot). Danach in `app.py`: `check_document(result, version_old, version_new)` mit denselben Versionen wie heute. Im Exportblock `export_document(..., checks.requirements)` innerhalb des bestehenden `try/except`. Die drei Word-Downloads erscheinen wie heute. Bei `protocol_error` folgt danach `st.error(f"Stiltreuer Export fehlgeschlagen: {protocol_error}")`, ohne Protokoll-Button, Warnungs-Expander und Erfolgsmeldung, also wie heute. Abschluss: kompletter Lauf `python -m pytest -q` grün, alle Rauchtests unverändert grün. | AC-SVC-05 (nutzt AC-SVC-03, AC-SVC-04) | `tests/test_architecture.py`, `src/goae/ui/app.py` | 1 h |

Gesamt: etwa 12,25 h. Nach jedem Task ist `python -m pytest -q` grün (bestehende 205 Tests, davon
3 `xfail`, plus die neuen). Die Größe entscheidet der IO beim Build-Gate (siehe A18).

Timebox-Regel für Task 3 und 4: Ist ein Rauchtest in der Timebox nicht stabil, wird kein
halbfertiger oder übersprungener Test eingecheckt. Der Befund kommt in `run.md`, der IO wird
informiert, und für diesen Teil gilt nur die manuelle Checkliste. Der Analyst hat alle Rauchtests in
`/tmp` gegen die heutige `app.py` ohne API erprobt.

## Testplan
| AC-ID | Testname | Art (unit / integration / feature / eval) |
|---|---|---|
| AC-SVC-01 | test_ac_svc_01_service_runs_analysis_check_export_without_streamlit | integration (Subprozess) |
| AC-SVC-02 | test_ac_svc_02_read_document_returns_text_and_bytes | unit |
| AC-SVC-02 | test_ac_svc_02_analysis_returns_proposals_marked_valid_or_rejected | unit |
| AC-SVC-02 | test_ac_svc_02_invented_quote_is_rejected | unit |
| AC-SVC-02 | test_ac_svc_02_requirements_block_passed_to_analysis_only_with_requirements | unit |
| AC-SVC-02 | test_ac_svc_02_requirement_sources_none_treated_as_empty | unit |
| AC-SVC-02 | test_ac_svc_02_split_proposals_sorts_valid_by_clause_and_keeps_rejected | unit |
| AC-SVC-02 | test_ac_svc_02_validation_logged_as_before_and_api_key_not_logged | unit (mit `isolated_llm_log`) |
| AC-SVC-03 | test_ac_svc_03_coverage_reports_mentioned_but_unaddressed_codes | integration (isolierte SQLite) |
| AC-SVC-03 | test_ac_svc_03_requirement_check_reports_used_and_conflicting | integration (isolierte SQLite) |
| AC-SVC-03 | test_ac_svc_03_requirement_check_counts_only_valid_proposals_in_clause_order | integration (isolierte SQLite) |
| AC-SVC-03 | test_ac_svc_03_no_requirement_check_without_requirements | integration (isolierte SQLite) |
| AC-SVC-04 | test_ac_svc_04_export_creates_three_word_files_and_protocol | integration (python-docx) |
| AC-SVC-04 | test_ac_svc_04_only_selected_proposals_are_exported | integration (python-docx) |
| AC-SVC-04 | test_ac_svc_04_protocol_contains_clause_reference_and_edited_text | integration (python-docx) |
| AC-SVC-04 | test_ac_svc_04_protocol_lists_active_requirements_and_gaps | integration (python-docx) |
| AC-SVC-04 | test_ac_svc_04_protocol_failure_keeps_three_word_files | integration (python-docx, monkeypatch) |
| AC-SVC-05 | test_ac_svc_05_ui_imports_from_avb_only_allowlisted_names | unit (AST) |
| AC-SVC-05 | test_ac_svc_05_ui_has_no_module_or_dynamic_imports_of_avb | unit (AST) |
| AC-SVC-05 | test_ac_svc_05_ui_imports_goae_service | unit (AST) |
| AC-SVC-05 | test_ac_svc_05_smoke_upload_and_analysis_show_results_and_log | integration (`AppTest`) |
| AC-SVC-05 | test_ac_svc_05_smoke_failing_analysis_shows_api_error | integration (`AppTest`) |
| AC-SVC-05 | test_ac_svc_05_smoke_avb_tab_renders_results_and_downloads | integration (`AppTest`) |
| AC-SVC-05 | test_ac_svc_05_smoke_protocol_failure_keeps_three_downloads | integration (`AppTest`) |
| AC-SVC-05 | test_ac_svc_05_smoke_golden_expander_reports_unloadable_case | integration (`AppTest`) |
| AC-SVC-06 | test_ac_svc_06_golden_case_passes_and_summary_sums_cost_and_duration | integration (tmp-Dateien, isolierte SQLite) |
| AC-SVC-06 | test_ac_svc_06_golden_case_fails_with_reasons (parametrisiert: Mindestzahl, Höchstzahl, Themen, Faktenwidersprüche) | integration |
| AC-SVC-06 | test_ac_svc_06_missing_reference_document_reported_via_callback_and_other_cases_run | integration |
| AC-SVC-06 | test_ac_svc_06_pdf_reference_document_is_loaded | integration (synthetische PDF) |

Prüfdetails:
- **Versionen:**
  - Service-Tests: "OLD"/"NEW" über `make_db`, wie in `tests/test_avb_coverage_check.py`.
    `check_document` bekommt sie immer ausdrücklich übergeben.
  - `AppTest`-Tests: "A_OLD"/"B_NEW", weil `list_versions` alphabetisch sortiert und die
    Oberfläche Index 0 als Basisversion nimmt.
- **Fake-Schlüssel:** Er wird überall zur Laufzeit zusammengesetzt: `"sk-" + "ant-" + "x" * 30`
  (siehe Patterns).
- **AC-SVC-02:**
  - Ein Dokument, eine Fake-Antwort mit einem gültigen Vorschlag und einem ausgedachten Zitat.
    Erwartet: `proposals` mit `valid=True` bzw. `valid=False`, die Notiz enthält
    "nicht wortwoertlich".
  - `split_proposals`: Zwei gültige Vorschläge (§ 4.1, § 2.1) kommen als `["§ 2.1", "§ 4.1"]`
    zurück, der verworfene steht in der zweiten Liste.
  - `requirement_sources=None` bei aktiven Vorgaben: Es gibt keinen Fehler, und im Log steht
    `requirements="keine"`.
  - Logging-Test: `analyze_document(..., api_key=FAKE_KEY, analyze_fn=fake)`. Danach Laufname
    "GoÄ-Analyse", Kontextschlüssel und Ereignis `validation` mit den Feldern wie heute. Der Text der
    Log-Datei enthält `FAKE_KEY` nicht. Das Fake bestätigt, dass es den Schlüssel bekommen hat.
- **AC-SVC-03:**
  - Der Text nennt Ziffer 1 und Ziffer 2, adressiert ist nur 1. Erwartet: `missed_codes == {"2"}`.
  - VG-01 ist in zwei gültigen Vorschlägen (§ 4.1, § 2.1) angewendet, VG-02 hat in der Bewertung
    `widerspruch_zur_neuen_goae`, VG-03 hängt nur an einem verworfenen Vorschlag. Erwartet:
    `used_in` von VG-01 ist `["§ 2.1", "§ 4.1"]`, VG-02 steht auf Widerspruch, VG-03 gilt nicht als
    angewendet.
- **AC-SVC-04:**
  - Ein synthetisches `.docx` wird im Test mit python-docx gebaut. Jede Datei wird mit
    `docx.Document(io.BytesIO(...))` geöffnet. Der Text wird über alle `w:t`-Knoten des Body
    gelesen, weil die Änderungsverfolgung neuen Text in `w:ins` legt und alten Text als `w:delText`
    (`_wrap_revisions`).
  - Änderungsverfolgung: neue Formulierung vorhanden, `w:ins` und `w:del` vorhanden.
  - Bereinigt: neue Formulierung vorhanden, Original-Zitat weg.
  - Markiert: neue Formulierung vorhanden.
  - Protokoll: Klauselbezug und neuer Text vorhanden, bei HITL-Änderung auch der ursprüngliche
    KI-Vorschlag.
  - Mit aktiven Vorgaben enthält das Protokoll "Abdeckung der Kundenvorgaben", die Vorgaben-IDs und
    das Lückenthema.
  - Ein nicht ausgewählter Vorschlag taucht in keiner Datei auf.
  - Protokollfehler: `goae.service.build_change_protocol_docx` wirft per `monkeypatch`. Erwartet:
    drei lesbare Word-Dateien, `protocol is None`, `protocol_error` enthält die Meldung.
- **AC-SVC-05, statisch:**
  - Der AST aller Module in `src/goae/ui/` wird untersucht. Erfasst werden:
    - `from goae.avb.<m> import <namen>`, inklusive `*`
    - `from goae.avb import <m>`
    - `from goae import avb`
    - `import goae` (bare, verboten, weil dann `goae.avb…` über Attribute erreichbar wäre)
    - `import goae.avb[.<m>] [as x]`
    - relative Importe (`level > 0`, gegen `goae.ui` aufgelöst)
    - String-Argumente von `importlib.import_module`/`__import__`, die mit `goae.avb` beginnen
  - Erlaubt ist nur die Allowlist. Aus `avb_updater` sind das `goae_basis_labels` und
    `get_provision_by_topic`. Aus `avb_requirements` sind es die Namen des Richtlinien-Reiters:
    `STATUS_LABELS`, `ORIGIN_LABELS`, `REVIEW_STATUS_LABELS`, `extract_requirements_text`,
    `parse_requirements`, `merge_requirement_sets`, `make_new_requirement`, `static_checks`,
    `review_requirements_llm`, `build_requirements_docx`.
  - Übergangseinträge nur zwischen Task 9 und 10.
  - `app.py` muss `goae.service` importieren.
- **AC-SVC-05, Rauchtests (`AppTest`):** gemeinsame Fixture.
  - `AppTest.from_file(<ROOT>/src/goae/ui/app.py, default_timeout=30)` mit
    `at.query_params["view"] = "avb"`.
  - `make_db` mit "A_OLD"/"B_NEW" (Ziffern 1 und 2), `isolated_llm_log`, `fresh_provisions_cache`.
  - `monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)`.
  - `goae.config.load_env` als No-op: `app.py` ruft `load_env()` mit `override=True` bei jedem Lauf
    auf und würde sonst die Fake-Variable mit Werten aus einer `.env` überschreiben.
  - `anthropic.Anthropic` als sofort fehlschlagende Funktion, also kein API-Aufruf.
  - Kennzahlen werden per Teilstring des Labels gefunden (Labels haben teils Emojis), Werte werden
    als Strings verglichen. Fehler- und Erfolgsmeldungen werden per Teilstring geprüft.
- **Test `smoke_upload_and_analysis_show_results_and_log` (Task 3):**
  - Ein Fake ersetzt `analyze_avb_agentic` in `goae.avb.avb_updater` **und** in `goae.service`. Es
    ruft `on_profiler_done` auf und merkt sich `requirements_block`.
  - `session_state["requirements"]` enthält eine Vorgabe VG-01.
  - Ablauf: `at.file_uploader[0].set_value(("Test_AVB.docx", <synthetisches .docx>, <docx-MIME>))`,
    Lauf, Klick auf den Button mit dem Label "GoÄ-Reform-Analyse starten", Lauf.
  - Erwartet:
    - keine Exception
    - "Validiert, freigebbar" = "1", "Verworfen (Quality Check)" = "1"
    - Das Fake hat einen Block mit "VG-01" bekommen.
    - Im isolierten Log gibt es den Lauf "GoÄ-Analyse" mit dem Ereignis `validation`.
- **Test `smoke_failing_analysis_shows_api_error` (Task 3):** Wie oben, aber das Fake wirft. Erwartet:
  `st.error` mit "Fehler beim API-Call" und keine Kennzahl "Validiert, freigebbar".
- **Gemeinsame Vorbelegung für Task 4:**
  - `session_state["avb_results"]` mit einem von Hand gebauten Ergebnis-Dict: Schlüssel aus
    `app.py` 825–842, synthetisches `.docx`, Vorgaben VG-01/VG-02 und Bewertung mit
    `widerspruch_zur_neuen_goae`.
  - `applied_<name> = True`.
  - Die Vorbelegung läuft nicht über den Service, damit der Test nicht von dem Code abhängt, den er
    absichern soll.
- **Test `smoke_avb_tab_renders_results_and_downloads` (Task 4):** Erwartet:
  - keine Exception
  - "Validiert, freigebbar" = "1", "Verworfen (Quality Check)" = "1"
  - Coverage-Warnung mit "nicht adressiert"
  - "Widerspruch zur neuen GoÄ" = "1"
  - Download-Keys `dl_tracked_`, `dl_inplace_clean_`, `dl_inplace_marked_` und `dl_protocol_<name>`
  - Erfolgsmeldung mit "Änderung(en) wurden"
- **Test `smoke_protocol_failure_keeps_three_downloads` (Task 4):**
  - `build_change_protocol_docx` wirft, gesetzt in `goae.avb.avb_updater` und in `goae.service`.
    In `goae.service` mit `raising=False`, weil das Attribut dort erst ab Task 6 existiert.
  - Erwartet: Die Keys `dl_tracked_`, `dl_inplace_clean_` und `dl_inplace_marked_<name>` sind da,
    kein `dl_protocol_<name>`, `st.error` mit "Stiltreuer Export fehlgeschlagen", keine
    Erfolgsmeldung.
- **Test `smoke_golden_expander_reports_unloadable_case` (Task 4):**
  - `avb_results` vorbelegt, weil der Expander sonst nicht erscheint (`app.py` 886–891).
  - `goae.config.GOLDEN_TEST_PATH` zeigt auf eine tmp-JSON mit `_disclaimer` und einem Fall, dessen
    `file_path` nicht existiert.
  - Ablauf: Klick auf `gt_run`.
  - Erwartet: `st.error` mit "Konnte" und dem Dokumentnamen, "Bestanden" = "0 / 0".
- **Rot-Gegenprobe in Task 3 und 4:** Ein erwarteter Wert wird probeweise geändert, der Test wird
  rot, die Änderung wird zurückgenommen und in `run.md` vermerkt. Die Rauchtests werden nach Task 4
  nicht mehr angepasst.
- **AC-SVC-06:**
  - `root=tmp_path`, ein Fall mit synthetischem `.docx`, ein Fall mit fehlender Datei. Erwartet:
    `on_not_loadable` wird mit Fall und Fehlertext aufgerufen, und der zweite Fall wird bewertet.
  - Der Faktenwiderspruch entsteht über eine Ziffer, die es in keiner Version gibt.
  - Die Summe wird aus `usage.estimated_cost_usd` und `usage.elapsed_seconds` gebildet.
  - Logik 1:1: Ein Fall mit `expected_codes_mentioned`, die nicht passen, besteht trotzdem, weil es
    kein neues Kriterium gibt.
  - Synthetische PDF mit `pypdf`:
    - Seite über `PdfWriter.add_blank_page`.
    - Content-Stream mit `set_data` und nur ASCII-Text, weil die Standardschrift Helvetica Umlaute
      verstümmelt.
    - Den Stream mit `page.replace_contents(...)` einhängen oder als indirektes Objekt.
    - Font-Ressource Helvetica.
    - Erwartet: Der Fall ist nicht "nicht ladbar", und die Fake-Analyse bekommt den ASCII-Text.
- **AC-SVC-01:**
  - Rahmen für den Aufruf aus dem Test:
    - Der Test schreibt das Skript als UTF-8 nach `tmp_path` und startet es mit `sys.executable`.
    - `cwd=tmp_path`, Timeout.
    - `env` ist eine Kopie von `os.environ` mit `ANTHROPIC_API_KEY=FAKE_KEY`. Der Wert überschreibt
      einen echten Schlüssel, der seit der Collection im Prozess stehen kann.
    - `PYTHONUTF8=1`.
    - `PYTHONPATH = os.pathsep.join([<ROOT>/src, bisheriger PYTHONPATH])`.
    - `subprocess.run(..., encoding="utf-8", errors="replace")`.
  - Das Skript macht:
    1. `sys.modules["streamlit"] = None` als erste Zeile.
    2. `import dotenv; dotenv.load_dotenv = <No-op>` vor dem ersten `goae`-Import. Sonst lädt
       `goae.config` beim Import eine echte `.env` aus dem Projekt- oder Elternordner mit
       `override=True`.
    3. `goae.core.db.DB_PATH` auf eine leere tmp-DB umleiten, `llm_logger.LOG_DIR`/`LOG_FILE` nach
       tmp.
    4. `anthropic.Anthropic` und `goae.service.analyze_avb_agentic` durch sofort fehlschlagende
       Funktionen ersetzen.
    5. Ein synthetisches `.docx` bauen und `read_document` → `analyze_document(analyze_fn=fake)` →
       `split_proposals` → `check_document` → `export_document` aufrufen.
    6. Die Ergebnisse prüfen:
       - ein gültiger und ein verworfener Vorschlag
       - erwartete `missed_codes`
       - drei Word-Dateien und Protokoll lassen sich öffnen und enthalten die neue Formulierung
       - `protocol_error is None`
       - `sys.modules.get("streamlit") is None`
    7. `OK` ausgeben. Der Test prüft Rückgabecode 0 und `OK`.

### Pflicht-Testarten dieser Story
- [x] Unit-Tests pro AC-ID. Jede AC-ID hat mindestens einen Test. AC-SVC-01, -04 und -06 sind
      Integrationstests, weil sie Prozess-, Datei- bzw. DB-Grenzen prüfen.
- [x] Integrationstest (mehrere Module: service, avb, core.db, llm_logger, python-docx, pypdf,
      Streamlit `AppTest`)
- [ ] Standard-Feature-Test des Projekts bleibt grün: entfällt, `feature_test_command` ist in
      `storyflow.toml` leer
- [ ] Feature-Test erweitert: nicht nötig, der Hauptablauf für Nutzer ändert sich nicht. Die
      `AppTest`-Rauchtests sichern ihn ab.
- [ ] Eval gegen Golden Set: Der Ablauf der Pipeline zieht um, Prompts und Modell bleiben. Die
      Entscheidung "Golden Set" ist offen. Im PR ausdrücklich als **"nicht evaluiert"** markieren,
      kein echter Lauf.

### Manuelle Rauchtest-Checkliste für die Abnahme (Mensch, echter Schlüssel, nur Beispiel-Dokumente)
Nur `Beispiel/Pfefferminzia_AVB.docx` und `Beispiel/Vorgaben_Richtlinien_GOAE_Beispiel.docx`
verwenden, keine Kundendokumente. Wenn möglich dieselben Schritte zum Vergleich auf dem Stand vor
dem Umbau ausführen.
- [ ] Reiter Richtlinien: Beispiel-Vorgaben hochladen. Anzeige wie bisher.
- [ ] Reiter AVB: Beispiel-AVB hochladen.
  - [ ] Zeichenzahl und Versionsauswahl erscheinen.
  - [ ] Analyse starten: Fortschritt zeigt Profiler und Updater.
- [ ] Ergebnisse:
  - [ ] Kennzahlen "Validiert" und "Verworfen", Dauer und Cache
  - [ ] 2-Step-Aufschlüsselung
  - [ ] Coverage-Meldung
  - [ ] Tabelle "Abdeckung Ihrer Vorgaben" und Lücken
  - [ ] verworfene Vorschläge mit Grund
  - [ ] Details einer Klausel inklusive GoÄ-Quelle
- [ ] Export: Einen Text anpassen, eine Klausel abwählen, "anwenden".
  - [ ] Vier Downloads erscheinen.
  - [ ] In Word: Änderungsverfolgung aktiv, Kommentare in der markierten Fassung, im Protokoll die
        angepasste Fassung und der ursprüngliche Vorschlag.
- [ ] Eine Lücke als Richtlinie übernehmen: Sie erscheint im Reiter Richtlinien. Nach dem Wechsel
      zurück bleiben die Ergebnisse sichtbar.
- [ ] Golden-Test-Set ausführen: Beide Fälle werden als "nicht ladbar" gemeldet (Referenzdokumente
      fehlen im Repo), "Bestanden 0 / 0".
- [ ] `?view=log`: Der Lauf "GoÄ-Analyse" mit dem Ereignis `validation` erscheint wie bisher.
- [ ] Diff Checker: Stichprobe unverändert.

## Risiken und Annahmen
- **Fake-Analyse ohne Änderung am Modellzugang:**
  - `analyze_fn` ist keyword-only und laut Docstring nur für Tests. Im Code steht
    `fn = analyze_fn or analyze_avb_agentic`, aufgelöst beim Aufruf. Deshalb greift die Testsperre
    über `monkeypatch` auf `goae.service.analyze_avb_agentic`.
  - Die Oberfläche übergibt `analyze_fn` nie.
  - Erzeugung des `anthropic`-Clients, `llm_logger`, Prompts und Modellwahl bleiben unberührt. Keine
    Factory (offene Entscheidung "Modellzugang").
  - `api_key` wird wie heute durchgereicht und ist im Docstring als Übergang gekennzeichnet.
  - Das Fake liegt in `tests/test_service.py` bzw. `tests/test_architecture.py`, `conftest.py` bleibt
    unverändert. Es hat dieselbe Signatur und dieselben Schlüssel wie `analyze_avb_agentic`
    (`avb_updater.py` 573–639).
- **Echte `.env` in Tests:**
  - `goae.config` ruft `load_env()` mit `override=True` schon beim Import auf, also bei der
    Collection. Ein echter Schlüssel kann deshalb im Testprozess stehen. Das ist vorbestehend.
  - Gegenmaßnahmen: `monkeypatch.setenv` mit `FAKE_KEY` in den Rauchtests, `load_env` als No-op für
    die `AppTest`-Läufe. Im Subprozess setzen `env` und das neutralisierte `dotenv.load_dotenv` den
    Fake-Schlüssel. Zusätzlich ist der Client-Bau überall gesperrt.
- **GoÄ-Versionen/DB in Tests:**
  - autouse-Fixture in `tests/test_service.py`, `make_db` in den Rauchtests.
  - Der Subprozess-Test leitet dieselben Attribute selbst um. Grund für den Subprozess: Ein
    Neu-Import von `goae.*` im selben Prozess würde zweite Modulkopien erzeugen. `make_db` würde
    dann nicht mehr greifen, und spätere Tests könnten die produktive DB öffnen.
  - `AppTest` läuft im selben Prozess. Die Funktionen in `app.py` lesen `db.DB_PATH` erst beim
    Aufruf, deshalb greift `make_db` dort.
- **Oberfläche unverändert:**
  - Im Standardfall gibt es keine bekannte Abweichung mehr:
    - Protokollfehler über `protocol_error`
    - Meldungen zu nicht ladbaren Fällen über `on_not_loadable`
    - Toter Code bleibt im Standardfall
  - Nachweis über fünf `AppTest`-Charakterisierungstests (vor und nach dem Umbau grün) und die
    manuelle Checkliste.
  - `AppTest` kann über `file_uploader` hochladen, damit sind Upload, Analyse-Schleife,
    `avb_error`-Anzeige und das Log aus der Oberfläche geprüft.
  - Nicht geprüft werden in `AppTest`: der Inhalt der Downloads (geprüft in AC-SVC-04), die
    `.doc`-Konvertierung (nur Windows mit Word, unverändert) und die sichtbaren Zwischenstände des
    Fortschrittsbalkens.
  - Richtlinien-Ansicht und Diff Checker bleiben unberührt. Anzeige-Helfer und Funktionen des
    Richtlinien-Reiters stehen auf der Allowlist, weil sie keine Analyse-, Validierungs-, Prüf- oder
    Exportfunktionen der AVB-Pipeline sind.
- **Golden-Test-Set 1:1:**
  - `n_updates` zählt die Roh-Vorschläge vor der Validierung.
  - Fehler der Analyse selbst brechen den Lauf weiter ab. Nur Ladefehler gelten als "nicht ladbar".
  - Es gibt keinen `llm_logger.run`.
  - Es gibt keine neuen Kriterien.
  - `pypdf` wird weiterhin erst im Funktionsrumpf importiert.
  - Die echten Referenzdokumente fehlen im Repo (bekannter `xfail`).
- **Automatisch mitgeprüft:** `test_config_and_layout.py` erfasst `service.py` automatisch (Imports
  lösen auf, kein `Path(__file__)`, keine alten flachen Importe). Der Service nimmt Pfade deshalb
  nur aus `goae.config` (`ROOT`).
- **Katalogsprache:** `docs/acceptance-scenarios.md` ist englisch, der Abschnitt SVC wird ebenfalls
  englisch geschrieben.
- **Testdateien:** Die `AppTest`-Rauchtests stehen in `tests/test_architecture.py`, damit die Story
  bei den Dateien der Spec bleibt. Eine eigene Datei wäre sauberer, braucht aber die Zustimmung
  des IO.
- **Datenschutz (Kundendokumente angekreuzt):**
  - Die Checkliste gilt im Review. Es gibt nur synthetische Texte und keine neuen Log-Einträge. Der
    Inhalt des Validierungs-Ereignisses wird unverändert verschoben.
  - Im PR steht die Datenschutz-Checkliste als **"vorbestehend, nicht verschlechtert"**.
  - Im PR ausdrücklich nennen: `protocol_error` und `not_loadable[].error` geben
    Exception-Texte weiter, auch mit Serverpfaden. Damit werden diese Texte Teil des
    Service-Vertrags (A10). Die Oberfläche zeigt sie wie heute an.
- **Vorgeschlagene Folge-Stories für den IO** (es werden keine Tickets angelegt):
  - (1) **Log-Inhalte:** `logs/llm_calls.jsonl` enthält Prompts mit Dokumentinhalten. Es sollen nur
    noch Metadaten protokolliert werden.
  - (2) **Exception-Texte:** `st.error` in der Oberfläche **und** die Service-Felder
    `protocol_error` und `not_loadable[].error` sollen nur noch Metadaten enthalten, ohne Inhalte
    und ohne Serverpfade (A10).
  - (3) **Upload-Limit:** `.streamlit/config.toml` steht auf `maxUploadSize = 51200` (MB, etwa
    50 GB), der Katalog AC-DRAFT-02 nennt 25 MB. Die Story so fassen, dass Typ- und Größenlimit aus
    der Konfiguration im Service greifen (`read_document`), nicht nur in Streamlit (A11).
    `.streamlit/**` ist ein Standard-Pfad.
- **Größe (A18):** etwa 12,25 h, über M laut Definition of Ready. Dem IO beim Build-Gate vorlegen.
  Möglicher Schnitt nur mit Zustimmung des IO: AC-SVC-06 als Folge-Story (Task 8, etwa 1,75 h). Das
  schwächt AC-SVC-05, weil der Golden-Block der Oberfläche dann weiter `analyze_avb_agentic`,
  `extract_docx_text` und `check_coverage` direkt aus `goae.avb` importiert. Diese Namen bräuchten
  eine Allowlist-Ausnahme.
- **Feature-Test (A17):** Der Subprozess-Test AC-SVC-01 deckt nur Teile des fehlenden Feature-Tests
  ab (synthetisches `.docx`, kein Beispiel-AVB). Er ersetzt ihn nicht. Der Feature-Test bleibt eine
  eigene Story, auch weil `storyflow.toml` geschützt ist.

## Plan-Review (nur Standard)
Grundlage: Zusammenfassung des Orchestrators (0 blocker, 2 major, 13 minor). Ein Review-Dokument
liegt im Repo nicht vor, die Nummern folgen der Zusammenfassung.
- **1 (major, Export ohne Funktionsverlust): eingearbeitet.** `ExportFiles.protocol` ist optional,
  dazu kommt `protocol_error`. Der Service fängt nur den Fehler bei `build_change_protocol_docx`.
  Die Oberfläche zeigt die drei Downloads wie heute und danach `st.error`. Abgesichert durch
  `test_ac_svc_04_protocol_failure_keeps_three_word_files` (Task 6) und, nach Analyse A2, durch den
  Rauchtest `smoke_protocol_failure_keeps_three_downloads` vor dem Umbau (Task 4).
- **2 (major, Oberfläche nachweisbar unverändert): eingearbeitet.** `AppTest`-Charakterisierung vor
  dem Umbau. Nach Analyse A1/A2 sind es fünf Tests in Task 3 und 4 (je mit Timebox), dazu die
  manuelle Checkliste nur mit Beispiel-Dokumenten.
- **3 (toter Code beim Analysestart): eingearbeitet wie vorgegeben.** Standard: Der Code bleibt,
  die Zusammenfassung läuft über `service.build_goae_reform_summary`. Option "entfernen, falls IO
  zustimmt" ist in Task 9 markiert. Der Import von `compare_versions` bleibt.
- **4 (Golden-Meldungen nach dem Spinner): eingearbeitet.** Callback `on_not_loadable(case, error)`.
- **5 (Denylist zu schwach): eingearbeitet.** Allowlist mit allen Importformen. Nach Analyse A8 auch
  `from goae import avb` und bare `import goae`. Übergangseinträge in Task 9, gestrichen in Task 10
  (zuerst rot).
- **6 (Golden-UI-Umbau zuordnen): eingearbeitet.** Der Golden-Umbau der Oberfläche liegt in Task 8
  zusammen mit dem Service.
- **7 (AC-SVC-01 eigener Task, Aufwand, Schnitt): eingearbeitet.** Task 7 ist eigenständig, der
  Schnitt ist korrekt beschrieben, die Größe entscheidet der IO.
- **8 (Aufteilung mehrfach berechnet): eingearbeitet.** `split_proposals(result)` ist die einzige
  Quelle. `export_document` bekommt `DocumentChecks.requirements` übergeben.
- **9 (Protokoll mit aktiven Vorgaben ungetestet): eingearbeitet.** Neuer Test
  `test_ac_svc_04_protocol_lists_active_requirements_and_gaps`.
- **10 (Subprozess-Test schärfen): eingearbeitet.** Sperren, `sys.modules.get("streamlit") is None`,
  inhaltliche Prüfung, `os.pathsep`. Nach Analyse A3/A14 ergänzt um Fake-Schlüssel in `env`,
  neutralisiertes `dotenv` und UTF-8.
- **11 (PDF-Zweig ungetestet): eingearbeitet.** Synthetische PDF. Nach Analyse A13 nur ASCII,
  `replace_contents` bzw. indirektes Objekt, der Fallback ist gestrichen.
- **12 (`requirement_sources=None`): eingearbeitet.** `None` wird zu `[]`, eigener Test.
- **13 (Datenschutz, vorbestehende Risiken): eingearbeitet ohne Tickets.** Folge-Stories unter
  Risiken, nach Analyse A10/A11 erweitert. Im PR "vorbestehend, nicht verschlechtert".
- **14 (Versionen festlegen, Golden-Logik 1:1): eingearbeitet.** `check_document` verlangt die
  Versionen. Tests nutzen feste Namen, nach Analyse A6 in `AppTest` "A_OLD"/"B_NEW".
  Golden-Kriterien 1:1. Annahme zur Auslegung, weil der Wortlaut nicht vorlag.
- **15 (Analyse): nicht eingearbeitet, bewusst unverändert.** Die Analyse ist inzwischen erfolgt,
  siehe unten.

## Analyse (nur Standard)
Befunde stehen in `analysis.json` (`analysis.py show GO-4`). Die Status-Felder dort setzt das
Plugin, nicht dieser Plan.

| ID | Schwere | Status | Wie bzw. warum |
|---|---|---|---|
| A1 | hoch | eingearbeitet | Task 3 enthält zwei Charakterisierungstests gegen die alte `app.py`. Der erste lädt per `file_uploader[0].set_value(...)` hoch und klickt "GoÄ-Reform-Analyse starten". Das Fake ersetzt `analyze_avb_agentic` in `goae.avb.avb_updater` und `goae.service`. Geprüft werden Kennzahlen, `requirements_block` und der Log-Eintrag (Lauf "GoÄ-Analyse", Ereignis `validation`). Der zweite nutzt ein werfendes Fake und erwartet "Fehler beim API-Call". Der Satz zu den Grenzen von `AppTest` ist korrigiert. Die vorbelegten Tests in Task 4 bauen das Ergebnis von Hand, also nicht zirkulär über den Service. |
| A2 | hoch | eingearbeitet | Rauchtest `smoke_protocol_failure_keeps_three_downloads` in Task 4, vor dem Umbau. Das Protokoll wirft (in `avb_updater` und in `service`, dort mit `raising=False`). Erwartet: drei Download-Keys, kein `dl_protocol_`, `st.error` "Stiltreuer Export fehlgeschlagen", keine Erfolgsmeldung. |
| A3 | niedrig | eingearbeitet | Subprozess: `env` mit Fake-Schlüssel und `dotenv.load_dotenv` als No-op vor dem ersten `goae`-Import. Begründung zu `goae.config` korrigiert (`load_env` läuft schon bei der Collection, siehe Risiken "Echte `.env` in Tests"). |
| A4 | niedrig | eingearbeitet | autouse-Fixture in `tests/test_service.py` mit `isolated_llm_log`, `make_db` (leer) und `fresh_provisions_cache` (Task 2). |
| A5 | niedrig | eingearbeitet | Golden-Rauchtest mit vorbelegtem `avb_results`, `_disclaimer` in der tmp-JSON und Fehlerprüfung per Teilstring. |
| A6 | niedrig | eingearbeitet | `AppTest`-Tests nutzen "A_OLD"/"B_NEW". |
| A7 | niedrig | eingearbeitet | Kennzahlen per Teilstring des Labels, Werte als Strings. |
| A8 | niedrig | eingearbeitet | Der AST-Test verbietet auch `from goae import avb` und bare `import goae` in `goae/ui`. |
| A9 | niedrig | eingearbeitet | `proposals` ist nur Rückgabe für AC-SVC-02. `split_proposals` ist die einzige Quelle für Oberfläche, Prüfung und Export. |
| A10 | niedrig | nicht eingearbeitet (Vorgabe) | Nur vermerkt: im PR genannt, Folge-Story "Exception-Texte" um `protocol_error` und `not_loadable[].error` erweitert. |
| A11 | niedrig | nicht eingearbeitet (Vorgabe) | Nur vermerkt: Folge-Story "Upload-Limit" so gefasst, dass das Limit im Service (`read_document`) greift. In GO-4 keine Änderung. |
| A12 | niedrig | eingearbeitet | `api_key` im Docstring als Übergang. `analyze_fn` keyword-only, "nur Tests", im Code `fn = analyze_fn or analyze_avb_agentic`. |
| A13 | niedrig | eingearbeitet | PDF nur mit ASCII-Text, `page.replace_contents(...)` bzw. indirektes Objekt, Fallback gestrichen. |
| A14 | niedrig | eingearbeitet | Subprozess mit `PYTHONUTF8=1`, Skript in UTF-8, `encoding="utf-8", errors="replace"`. |
| A15 | niedrig | eingearbeitet | `from pypdf import PdfReader` bleibt im Funktionsrumpf von `run_golden_test_set`. |
| A16 | niedrig | eingearbeitet | Logging-Test ruft `analyze_document(..., api_key=FAKE_KEY)` auf und prüft dann das Log. Umbenannt in `..._and_api_key_not_logged`. |
| A17 | niedrig | eingearbeitet | Formulierung abgeschwächt: Der Subprozess-Test ersetzt den Feature-Test nicht. |
| A18 | niedrig | nicht eingearbeitet (Vorgabe) | Nur vermerkt: Größe etwa 12,25 h, Entscheidung durch den IO beim Build-Gate. Ein Schnitt bei AC-SVC-06 schwächt AC-SVC-05. |
