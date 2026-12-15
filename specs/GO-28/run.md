# GO-28 – Laufprotokoll

- Vorgangstyp vom Menschen bestätigt: Story (Child Work Item von Epic GO-4).
- Umfang eingegrenzt (Franziska Hirzinger, 15.12.2026): nur vorhandene Pipeline; "library blocks" entfallen.
- Modus: standard (Router: Secrets oder Konfiguration angekreuzt; src/goae/config.py).
- Interview (15.12.2026): Speichern von Kundendokumenten laut Hub erlaubt; SQLAlchemy; Speicherordner per Einstellung (lokal var/, Container /data); nur Service.
- Hub-Abgleich (15.12.2026): Im Test-Hub sind #6 (Aufbewahrung/Löschung) und #9 (Upload ohne Inhaltsprüfung) noch offen. Laut Franziska Hirzinger im echten Projekt entschieden; Eintrag im Hub fehlt nur in der Testumgebung. Daher nicht blockiert.
- Plan: Planer; unabhängiges Plan-Review (0 blocker, 2 major, 11 minor) eingearbeitet.
- Analyse: 0 kritisch, 1 hoch (A1, im Plan aufgelöst), 11 niedrig (eingearbeitet bzw. als Risiko/Folge-Story geführt).
- Build-Gate (15.12.2026): freigegeben von Franziska Hirzinger.
- Start: Branch feature/GO-28-speicher-grundlage-dokumente-analysen, Issue #13, Draft-PR #14 (REST). Jira (Probebetrieb): würde GO-28 auf In Progress setzen, zuweisen und mit Branch und PR-Link kommentieren.

## Build (Standard, ein Builder pro Task)

Vor Task 1: `SQLAlchemy==2.1.10` in `.venv-local` installiert (Import ok). Baseline 305 passed, 1 xfailed.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 1 | test_ac_ops_02_database_url_from_env | ja (AttributeError, `database_url` fehlt) | ja | 0a1d44c |
| 1 | test_ac_ops_02_default_url_is_sqlite_file_in_storage_dir | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_02_postgres_url_passed_through_unchanged | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_02_sqlalchemy_pinned_in_requirements | ja (Zeile fehlte) | ja | 0a1d44c |
| 1 | test_ac_ops_03_storage_dir_from_env | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_03_default_storage_dir_is_root_var | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_03_var_is_gitignored | ja (`var/` fehlte) | ja | 0a1d44c |

Task 1: Suite 312 passed, 1 xfailed (305 + 7 neue). Keine Abweichungen vom Plan.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 2 | test_ac_ops_02_store_uses_configured_url | ja (Fixture `isolated_store` scheitert: `goae.core.store` fehlt, Suite rot) | ja | 1dc716c |
| 2 | test_ac_ops_02_store_code_has_no_hardwired_db_or_sqlite_sql | ja (ImportError, `store.py` fehlt) | ja | 1dc716c |
| 2 | test_ac_ops_02_database_url_password_not_in_errors_or_logs | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_ops_02_unreachable_postgres_without_driver_hides_password (Zusatz, Plan A9) | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_ops_02_unwritable_storage_dir_is_config_error_without_path (Zusatz, Plan A9) | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_ops_03_store_takes_paths_only_from_config | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_ops_03_import_creates_no_files | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_sec_05_engine_created_with_hide_parameters | ja (ImportError) | ja | 1dc716c |
| 2 | test_ac_sec_05_new_id_is_hex_and_check_id_rejects_everything_else (Zusatz, deckt `_new_id`/`_check_id`) | ja (ImportError) | ja | 1dc716c |
| 2 | test_core_modules_import_without_streamlit[goae.core.store] (bestehender Test erweitert) | ja (Modul fehlte) | ja | 1dc716c |

Task 2: Suite 325 passed, 1 xfailed (10 neue Tests). Rot-Lauf: die autouse-Fixture `isolated_store` importiert `store`, daher waren vor der Implementierung alle Tests der Suite rot (Fehler im Setup).
Abweichungen: (1) Drei Zusatztests (A9 optional: Postgres ohne Treiber, nicht anlegbarer Ordner; `_new_id`/`_check_id`), nicht im Testplan, damit der Code test-first entsteht. (2) Die in Task 1 gemeldete Suite-Zahl 312 passt nicht zum gemessenen Stand vor Task 2 (315 passed bei HEAD 2c5ed86); die 10 neuen Tests ergeben 325. (3) `StoreConfigError` enthält nie die URL (auch nicht mit `hide_password`), nur einen festen Text.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 3 | test_ac_ops_03_documents_and_db_live_under_storage_dir | ja (AttributeError, `put_document` fehlt) | ja | 497099d |
| 3 | test_ac_pers_01_document_file_named_by_sha256 | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_pers_01_same_document_twice_one_file_two_ids_same_checksum | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_pers_01_db_row_has_checksum_name_size_not_content | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_pers_01_corrupted_existing_file_is_repaired_on_store | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_pers_01_load_detects_corrupted_file_without_content_in_error | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_sec_05_traversal_name_stays_inside_storage_dir (4 Parameter) | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_sec_05_document_loaded_only_by_id | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_sec_05_invalid_id_rejected_before_any_access | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_sec_05_manipulated_checksum_entry_rejected_without_path_access | ja (AttributeError) | ja | 497099d |
| 3 | test_ac_sec_05_errors_name_only_id_or_checksum | ja (AttributeError) | ja | 497099d |

Task 3: Suite 339 passed, 1 xfailed (325 + 14 Testfälle aus 11 Testfunktionen). Keine Planabweichung.
Hinweise: (1) Rot war überall ein AttributeError wegen fehlender Funktion, ein inhaltlicher Fehlschlag ohne Implementierung ist nicht möglich. (2) `get_document` meldet DB-Lesefehler als Basis-`StoreError` (Plan nennt dafür keine eigene Unterklasse); Fehlertexte nur mit ID/Prüfsumme, ohne Cause und Context. (3) Bei manipulierter Prüfsumme nennt der Fehler nur die ID, nicht den manipulierten Wert.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 4 | test_ac_pers_02_store_analysis_roundtrip_after_new_connection | ja (AttributeError, `put_analysis` fehlt) | ja | a1bd1e9 |
| 4 | test_ac_pers_02_get_analysis_unknown_or_invalid_id_names_no_value (Zusatz) | ja (AttributeError) | ja | a1bd1e9 |
| 4 | test_ac_pers_02_save_analysis_for_unknown_document_fails_with_id_only | ja (AttributeError) | ja | a1bd1e9 |
| 4 | test_ac_sec_05_db_errors_hide_parameters (Dokument- und Analysefall, Marker, caplog, Cause/Context None, kein `params`) | ja (AttributeError) | ja | a1bd1e9 |

Task 4: Suite 343 passed, 1 xfailed (339 + 4 neue).
Abweichungen: (1) Ein Zusatztest (`get_analysis` mit unbekannter/ungültiger ID), nicht im Testplan. (2) Rot war ein AttributeError wegen fehlender Funktionen. (3) Der Test `db_errors_hide_parameters` besteht dank Übersetzung an der Modulgrenze; `hide_parameters` selbst belegt `test_ac_sec_05_engine_created_with_hide_parameters`. (4) `get_analysis` meldet DB-Lesefehler als Basis-`StoreError` (wie `get_document`).

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 5a | test_ac_pers_01_service_store_and_load_document_roundtrip | ja (AttributeError, `store_document` fehlt) | ja | 6072491 |
| 5a | test_ac_sec_05_service_load_document_only_by_id | ja (AttributeError) | ja | 6072491 |

Task 5a: Suite 345 passed, 1 xfailed (343 + 2 neue). `__all__` und test_architecture.py unverändert (A1), nur Kommentar. Keine Planabweichung.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 5b | test_ac_pers_02_proposals_keep_valid_and_rejected_status | ja (AttributeError, `save_analysis` fehlt) | ja | e47cea4 |
| 5b | test_ac_pers_02_loaded_proposals_match_revalidation | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_load_analysis_returns_snapshot_without_revalidation | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_versions_and_model_from_columns_only | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_payload_has_no_text_and_no_raw_bytes | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_serialization_error_names_only_key (2 Fälle: Objekt mit Marker, NaN) | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_save_analysis_without_proposals_names_only_key (Zusatz, Analyse A8) | ja (AttributeError) | ja | e47cea4 |
| 5b | test_ac_pers_02_service_analyze_store_save_reload_equals_original (Integration, Fake-Analyse) | ja (AttributeError) | ja | e47cea4 |

Task 5b: Suite 354 passed, 1 xfailed (345 + 9 Testfälle aus 8 Testfunktionen). `__all__`, UI und `split_proposals` unverändert.
Abweichungen: (1) Ein Zusatztest für fehlendes `proposals` (Analyse A8, nicht im Testplan); `save_analysis` prüft zudem, dass `version_old`, `version_new` und `model` vorhanden sind (ValueError nur mit Schlüssel). (2) `load_analysis` wirft bei nicht rekonstruierbaren Dataclass-Payloads (R8) einen `ValueError` nur mit Schlüssel; im Plan nicht ausdrücklich vorgesehen. (3) Rot war überall ein AttributeError wegen fehlender Funktionen.

## Verify und Ship
- Gate grün (354 passed, 1 xfailed).
- Test-Reviewer: ok, 0 blocker/major, 5 minor (40 Mutationen, 36 erkannt). Code-Reviewer inkl. Datenschutz-Checkliste: ok, 0 blocker/major, 7 minor.
- Hinweis: Während des Builds (17:32) entstand einmalig ein var/ im Projektordner mit synthetischen Testdaten (manuelle Probe); die Suite selbst legt kein var/ an (geprüft). Entfernt; var/ ist ignoriert.
- PR #14 auf bereit gesetzt, Issue #13 Checkliste abgehakt.
- Jira (Probebetrieb): würde Kommentar mit PR-Link und Gate-Ergebnis anlegen; kein Statuswechsel ("In Review" fehlt).
- Doku-Entwurf: entfällt (kein für Nutzer sichtbares Verhalten).
- Abnahme durch Intent Owner: offen.
