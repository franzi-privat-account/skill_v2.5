# Nachweis GO-28

## Gate (evidence.json)
| Prüfung | Ergebnis |
|---|---|
| Tests | PASS (354 passed, 1 xfailed – vorbestehend, nicht GO-28) |
| Lint | nicht konfiguriert (`lint_command = ""`) |
| Form der Spec | PASS (status reviewed, Franziska Hirzinger, 15.12.2026) |
| Freigaben und Analyse | PASS (Spec und Build freigegeben; Analyse abgeschlossen, kein kritischer Befund offen) |
| AC-ID-Traceability | PASS (5/5) |
| Secret-Scan | PASS |

## AC-Abdeckung
| AC-ID | Tests (Auswahl, alle in `tests/test_store.py`) | Rot gesehen | Grün | Abdeckung |
|---|---|---|---|---|
| AC-OPS-02 | `test_ac_ops_02_database_url_from_env`, `…_default_url_is_sqlite_file_in_storage_dir`, `…_store_code_has_no_hardwired_db_or_sqlite_sql`, `…_database_url_password_not_in_errors_or_logs` | ja (fehlende Funktionen; Mutationen) | ja | vollständig |
| AC-PERS-01 | `test_ac_pers_01_same_document_twice_one_file_same_checksum`, `…_repairs_corrupt_file`, `…_service_store_and_load_document_roundtrip` | ja | ja | vollständig |
| AC-SEC-05 | `test_ac_sec_05_traversal_name_stays_inside_storage_dir`, `…_invalid_id_rejected_before_any_access`, `…_engine_created_with_hide_parameters`, `…_db_errors_hide_parameters`, `…_service_load_document_only_by_id` | ja | ja | teilweise: Organisationsbezug folgt mit Login/Mandanten |
| AC-PERS-02 | `test_ac_pers_02_service_analyze_store_save_reload_equals_original` (Integration), `…_loaded_proposals_match_revalidation`, `…_load_analysis_returns_snapshot_without_revalidation`, `…_versions_and_model_from_columns_only` | ja | ja | vollständig |
| AC-OPS-03 | `test_ac_ops_03_storage_dir_from_env`, `…_default_storage_dir_is_root_var`, `…_documents_and_db_live_under_storage_dir`, `…_import_creates_no_files` | ja | ja | teilweise: Container-Volume `/data` folgt mit Infra-Story |

"Rot gesehen" ist je Task meist über fehlende Funktionen belegt; inhaltlich hat der Test-Reviewer 40 Mutationen gesetzt, 36 wurden erkannt (1 wirkungsgleich, 3 siehe minor).

## Review-Befunde
| Reviewer | Schwere | Befund | Lösung |
|---|---|---|---|
| Test-Reviewer | minor | AST-Prüfung auf SQLite-SQL lückenhaft (Dialekt-Import, PRAGMA) | offen, im PR |
| Test-Reviewer | minor | Traversal-Test sieht Schreibvorgänge außerhalb `tmp_path` nicht | offen, im PR |
| Test-Reviewer | minor | Testname `db_errors_hide_parameters` verspricht mehr, als er belegt | offen, im PR |
| Test-Reviewer | minor | Versionen-aus-Spalten-Test optional schärfen | offen |
| Test-Reviewer | minor | "Rot gesehen" nur über fehlende Funktionen | Mutationen gleichen aus; Hinweis für künftige Läufe |
| Code-Reviewer | minor | `_engine()` ohne Lock beim ersten Zugriff (Streamlit-Threads) | offen, vor UI-Anbindung |
| Code-Reviewer | minor | Jeder Engine-Fehler als "Konfiguration" ohne Diagnose | offen (GO-36/App Insights) |
| Code-Reviewer | minor | SHA-256 in Fehlertexten ist ein Dokument-Fingerabdruck | Intent Owner entscheidet (zulässiges Metadatum?) |
| Code-Reviewer | minor | `load_analysis` verlangt `requirements`, `save_analysis` nicht | offen |
| Code-Reviewer | minor | möglicher fd-Leak bei `os.fdopen` | offen |
| Code-Reviewer | minor | stiller Rückfall auf `ROOT/var` im Container | Infra-Folge-Story |
| Code-Reviewer | minor | kein Löschen/Aufbewahrungskonzept | Folge-Story, Datenschutzbeauftragten vor UI-Anbindung einbinden |

## Datenschutz-Checkliste (Code-Reviewer)
- [x] Keine Dokumentinhalte in Logs, Telemetrie oder Exceptions (Store loggt nichts; Fehler nur mit ID/Prüfsumme; `hide_parameters=True`; `__cause__`/`__context__` leer)
- [x] Keine echten Dokumente in Tests oder Fixtures
- [x] Daten verlassen die Plattform nur Richtung freigegebenem Endpunkt (keine neuen Ziele)
- [~] Zugriff nur nach SSO: unverändert; vor UI-Anbindung Zugriffstrennung nötig
- [~] Speicherung unter `/data` und Upload-Limits: Container-Teil und Limits als Folge-Stories

## Fix-Versuche
0 von 3 (keine blocker/major).

## Abnahme durch Intent Owner
offen

## Offene Punkte für den PR-Review
- Neue Laufzeitabhängigkeit SQLAlchemy 2.1.10 auch für die Oberfläche: bestehende venvs einmal `pip install -r requirements.txt`.
- Folge-Stories: Infra (`GOAE_STORAGE_DIR=/data`, Volume, keine `.env` im Image), Upload-Limits (Typ/Größe), Löschung/Aufbewahrung, UI-Anbindung mit Zugriffstrennung.
- `.env` wird mit `override=True` geladen und schlägt Container-Variablen (bestehendes Verhalten).
- Keine Änderung an Prompts oder Pipeline: kein Eval nötig.
