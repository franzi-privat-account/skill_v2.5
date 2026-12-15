# Plan GO-28

## Ansatz
Ein neues Modul `src/goae/core/store.py` spricht die Datenbank nur über SQLAlchemy an (ORM, Typ
`sqlalchemy.JSON`, kein eigenes SQL). Dokumentdateien liegen nach Prüfsumme benannt im Dateisystem,
Analyseergebnisse stehen als JSON-Payload in der Datenbank. Pfade und Datenbank-URL kommen nach dem
Pattern "Alle Pfade aus `goae.config`" aus neuen Funktionen in `config.py`, die die Umgebung bei jedem
Aufruf neu lesen. Das Modul legt beim Import nichts an. Eine autouse-Fixture in `tests/conftest.py` leitet
den Speicher jedes Tests nach `tmp_path` um, so wie `make_db` und `isolated_llm_log`.
`goae.service` reicht das Ganze über vier Funktionen weiter: `store_document`, `load_document`,
`save_analysis`, `load_analysis`. Die Oberfläche bleibt unverändert (Nicht-Ziel).
Fehler verlassen `store.py` nur als eigene `StoreError`-Klassen. Sie enthalten nur Metadaten (ID,
Prüfsumme, Status) und haben weder Cause noch Context. Logs enthalten keine Inhalte. Alle Testdaten sind
synthetisch.

### Entscheidung: Prüfstatus beim Laden (Analyse-Befund A1)
- `load_analysis()["proposals"]` ist ein **Snapshot** der beim Speichern vorliegenden validierten
  Vorschläge. Beim Laden wird nicht neu validiert.
- Die nachgelagerten Funktionen `split_proposals` und damit `check_document` (und in der Oberfläche
  `app.py`) validieren **bewusst neu** aus `text` und `updates` und lesen `proposals` nicht.
  `split_proposals` bleibt unverändert, weil die Validierungslogik ein Nicht-Ziel ist.
- Bei echten, unveränderten Ergebnissen stimmen beide überein, weil die Validierung deterministisch ist
  und `text` und `updates` unverändert gespeichert bzw. wiederhergestellt werden. Das belegt
  `test_ac_pers_02_loaded_proposals_match_revalidation`.
- Weichen gespeicherte Flags ab, etwa nach einer späteren Änderung der Validierungslogik, gilt für alle
  nachgelagerten Funktionen der neu validierte Stand. Der Snapshot dokumentiert nur den Stand zum
  Analysezeitpunkt. Das belegt `test_ac_pers_02_load_analysis_returns_snapshot_without_revalidation`.
- So steht es im Docstring von `load_analysis` und im PR.

### Entwurf im Detail
**config.py** (neue Funktionen, keine neuen Modulkonstanten mit Umgebungswerten):
- `storage_dir() -> Path`: Liest `GOAE_STORAGE_DIR`, sonst `ROOT / "var"`, jeweils mit `.resolve()`.
  `ROOT` wird zur Laufzeit gelesen. Ordner werden hier nicht angelegt.
- `documents_dir() -> Path`: Gibt `storage_dir() / "documents"` zurück.
- `database_url() -> str`: Liest `GOAE_DATABASE_URL`, sonst
  `"sqlite:///" + (storage_dir() / "goae_store.db").as_posix()`. Das ist der einzige Ort im Code mit
  `sqlite`. Mit `as_posix()` gibt es keine Backslashes unter Windows.
- `load_env()` bleibt unverändert (siehe R3).

**core/store.py** (neu):
- Fehlerklassen:
  - Basis `StoreError` mit den Unterklassen `DocumentNotFound`, `AnalysisNotFound`, `DocumentCorrupt`,
    `StoreConfigError` und `StoreWriteError`.
  - Alle öffentlichen Funktionen fangen `SQLAlchemyError` bzw. `OSError` an der Modulgrenze ab. Der eigene
    Fehler wird **außerhalb** des `except`-Blocks geworfen (Flag setzen, dann `raise ... from None`).
    Damit sind `__cause__` und `__context__` `None`, und es hängt kein `.params` der
    SQLAlchemy-Exception am Fehler.
  - Fehlertexte nennen nur Operation, gültige ID bzw. Prüfsumme und Status.
- Deklarative Modelle (SQLAlchemy 2.x, `DeclarativeBase`, `Mapped`, `mapped_column`):
  - `documents`: `id` (String 32, uuid4-hex), `sha256` (String 64, Index, nicht unique), `original_name`
    (String), `size` (Integer), `created_at` (DateTime).
  - `analysis_results`: `id` (uuid4-hex), `document_id` (ForeignKey `documents.id`), `version_old`,
    `version_new`, `model` (String), `created_at`, `payload` (`sqlalchemy.JSON`).
  - `created_at` wird einheitlich als naive UTC-Zeit gespeichert
    (`datetime.now(timezone.utc).replace(tzinfo=None)`). SQLite liefert nach dem Neuladen ohnehin naive
    Werte (Analyse A6).
- `_new_id() -> str` liefert `uuid.uuid4().hex`. Die Funktion ist eigenständig, damit Tests eine
  ID-Kollision erzwingen können.
- `_check_id(value)` prüft `^[0-9a-f]{32}$` **vor jedem DB- und Dateizugriff**. Eine ungültige ID ergibt
  `DocumentNotFound("Dokument nicht gefunden (ungültige ID)")` bzw. das Gegenstück für Analysen. Der Wert
  wird nie in den Fehlertext übernommen (Analyse A9).
- `_engine()`:
  - Wird bei jedem Aufruf über `config.database_url()` ermittelt und pro URL in einem Modul-Dict gecacht.
  - Erzeugt mit `create_engine(url, hide_parameters=True)`, `echo` bleibt beim Default (in 2.1.10 `None`).
  - Beim ersten Zugriff legt die Funktion `config.storage_dir()` an und ruft
    `Base.metadata.create_all(engine)` auf. Migrationen kommen erst mit GO-29. Es gibt keine
    `connect_args` und keine Pragmas.
  - Schlägt das Erzeugen der Engine fehl, entsteht ein `StoreConfigError`, höchstens mit
    `make_url(url).render_as_string(hide_password=True)`. Es gilt dasselbe Muster außerhalb des
    `except`-Blocks.
  - Die URL wird nie geloggt.
- `reset()`: Ruft `dispose()` für alle gecachten Engines auf und leert den Cache. So simulieren Tests den
  Neustart (neue Verbindung), und die Fixture räumt damit auf.
- `put_document(name, raw_bytes) -> str`:
  1. SHA-256 berechnen. Ziel ist `config.documents_dir()/<sha[:2]>/<sha>`.
  2. Existiert die Zieldatei und stimmt ihre Prüfsumme, wird nichts geschrieben.
  3. Fehlt sie oder weicht ihre Prüfsumme ab, werden die Bytes in eine Temp-Datei aus
     `tempfile.mkstemp(dir=<Zielordner>)` geschrieben und per `os.replace` an ihren Platz gebracht. Das
     repariert eine beschädigte Datei. Im `finally` wird die Temp-Datei gelöscht, falls sie noch existiert.
  4. Danach entsteht eine neue Zeile in `documents`. Der Originalname geht nie in einen Pfad.
- `get_document(document_id) -> dict` gibt `{"id", "name", "sha256", "size", "raw_bytes"}` zurück.
  - Zuerst wird die ID geprüft.
  - Der Pfad entsteht nur aus der gespeicherten Prüfsumme. Sie wird vor jedem Dateizugriff gegen
    `^[0-9a-f]{64}$` geprüft. Ein manipulierter Eintrag (z. B. `../../x`) führt zu `DocumentCorrupt`, ohne
    Pfadzugriff.
  - Nach dem Lesen wird die Prüfsumme kontrolliert.
- `put_analysis(document_id, payload, *, version_old, version_new, model) -> str` und
  `get_analysis(analysis_id) -> dict` (Rückgabe: `payload`, `document_id`, `version_old`, `version_new`,
  `model`, `created_at`). Ob das Dokument existiert, prüft `put_analysis` im Code. Fremdschlüssel erzwingt
  SQLite ohne Pragma nicht, und Pragmas wären SQLite-spezifisch.
- In `store.py` steht kein `os.environ`/`getenv`, kein `__file__` und kein `"/data"`- oder
  `"var"`-Literal. Auch Kommentare und Docstrings dort enthalten kein "sqlite".
- Logging, falls überhaupt nötig, nur über Metadaten (`id`, `size`, Status).

**service.py** (die Serialisierung gehört hierher, weil nur der Service die Ergebnisform kennt):
- `store_document(name, raw_bytes) -> str` ruft `store.put_document` auf.
- `load_document(document_id) -> dict` gibt die Form von `read_document` (`name`, `text`, `raw_bytes`)
  plus `document_id` zurück. Docstring: "nur .docx". Der Text wird mit `extract_docx_text` extrahiert,
  andere Typen schlagen fehl, wie bei `read_document`.
- `save_analysis(document_id, result) -> str`:
  - Die Payload ist das Ergebnis-Dict ohne `text`, `raw_bytes`, `name`, `version_old`, `version_new` und
    `model`. Die drei letzten gehen nur in die Spalten, `name` kommt aus dem Dokument. So hat jedes Feld
    genau eine Quelle.
  - `proposals` (`ValidatedUpdate`, `@dataclass` in `avb_updater.py`) und `requirements` (`Requirement`,
    `@dataclass` in `avb_requirements.py`) werden per `dataclasses.asdict` zu Dicts.
  - Danach folgt eine Prüfung mit `json.dumps(payload, allow_nan=False)`. Scheitern `asdict` oder
    `json.dumps`, entsteht ein `ValueError`, der nur den obersten Schlüssel nennt. Er wird außerhalb des
    `except`-Blocks geworfen, ohne Cause und ohne Context.
  - **Grenzen, im Docstring und im PR dokumentiert (Analyse A7):** Nur String-Schlüssel (andere werden
    von JSON still zu Strings), Tupel werden zu Listen, keine NaN/Infinity (abgelehnt).
    "Verlustfrei" gilt für die heutigen Ergebnisformen.
- `load_analysis(analysis_id) -> dict`:
  - Baut `ValidatedUpdate(**d)` und `Requirement(**d)` wieder auf und liefert `proposals` als
    Snapshot (siehe Entscheidung oben).
  - `version_old`, `version_new` und `model` kommen nur aus den Spalten. `name`, `text` und `raw_bytes`
    kommen über `load_document(document_id)`.
  - Das Ergebnis hat dieselbe Form wie die Rückgabe von `analyze_document`.
- `__all__` bleibt unverändert. Darüber kommt ein Kommentar: "Speicherfunktionen (`store_document`,
  `load_document`, `save_analysis`, `load_analysis`, GO-28) sind öffentlich für Nicht-UI-Aufrufer und
  bewusst nicht in `__all__`, das die Schnittstelle der Oberfläche festlegt." `tests/test_architecture.py`
  bleibt unverändert (A1 unter Annahmen).

**tests/conftest.py**:
- Neue Fixture `isolated_store` mit `autouse=True` (Analyse A12). Sie setzt
  `GOAE_STORAGE_DIR=tmp_path/"storage"` per setenv, entfernt `GOAE_DATABASE_URL` per delenv und ruft nach
  dem Test `store.reset()` auf. `store` wird in der Fixture importiert, nicht auf Modulebene.
- Begründung für autouse: Kein Test, auch kein künftiger und keiner über Service oder UI, darf in
  `ROOT/var` oder in eine per `.env` konfigurierte echte Datenbank schreiben.
- Einzelne Tests überschreiben die Variablen bei Bedarf selbst, z. B. der Default-Test mit delenv und
  gepatchtem `ROOT`. Der Subprozess-Test setzt seine Umgebung explizit.

## Tasks
Jeder Task beginnt mit den Tests aus dem Testplan (Spalte "Task"). Sie schlagen zuerst fehl, danach wird
gebaut.

| # | Task | AC-IDs | Dateien | Abhängig von | Aufwand |
|---|---|---|---|---|---|
| 1 | **Erster Schritt:** `SQLAlchemy==2.1.10` in `.venv-local` installieren (`pip install -r requirements.txt` nach der Änderung), Import prüfen. Dann Tests zuerst; `storage_dir()` (mit `resolve()`), `documents_dir()`, `database_url()` in `config.py`; `var/` in `.gitignore`; in `requirements.txt` die Zeile `SQLAlchemy==2.1.10` mit Kommentar (GO-28, D4) **vor** `pytest` einfügen und sicherstellen, dass die Datei mit Zeilenumbruch endet (Analyse A2) | AC-OPS-02, AC-OPS-03 | `src/goae/config.py`, `.gitignore`, `requirements.txt`, `tests/test_store.py` | – | < 1 h |
| 2 | Tests zuerst; autouse-Fixture `isolated_store` in `conftest.py`; Grundgerüst `store.py`: Fehlerklassen und Übersetzung an der Modulgrenze, Modelle, `_new_id`, `_check_id`, Engine-Cache mit `hide_parameters=True`, `StoreConfigError` ohne URL/Passwort, `reset()`, Schema erst beim ersten Zugriff; statische AST-Tests; Import-Test im Subprozess; `"goae.core.store"` in die Parameterliste von `test_core_modules_import_without_streamlit` aufnehmen (Erweiterung, keine Abschwächung) | AC-OPS-02, AC-OPS-03, AC-SEC-05 | `src/goae/core/store.py`, `tests/conftest.py`, `tests/test_store.py`, `tests/test_config_and_layout.py` | 1 | < 1,5 h |
| 3 | Tests zuerst; Dokumentenspeicher `put_document`/`get_document`: Prüfsummen-Pfad, Temp-Datei mit `mkstemp` + `os.replace` + `finally`, Reparatur abweichender Dateien, Dedupe, ID- und Prüfsummen-Format vor jedem Zugriff prüfen, Fehler ohne Inhalte; Lage von DB und Dokumenten unter dem Speicherordner | AC-PERS-01, AC-SEC-05, AC-OPS-03 | `src/goae/core/store.py`, `tests/test_store.py` | 2 | < 1,5 h |
| 4 | Tests zuerst; `put_analysis`/`get_analysis` (JSON-Payload, Versionen und Modell als Spalten, naive UTC-Zeit für `created_at`, Existenzprüfung des Dokuments); Test auf übersetzte DB-Fehler (Dokument- und Analysefall) | AC-PERS-02, AC-SEC-05 | `src/goae/core/store.py`, `tests/test_store.py` | 2, 3 | < 1 h |
| 5a | Tests zuerst; `service.store_document` und `service.load_document` (Docstring "nur .docx"); Kommentar an `__all__` | AC-PERS-01, AC-SEC-05 | `src/goae/service.py`, `tests/test_store.py` | 3 | < 1 h |
| 5b | Tests zuerst; `service.save_analysis`/`load_analysis` mit (De-)Serialisierung von `ValidatedUpdate` und `Requirement`, `allow_nan=False`, Fehler nur mit Schlüssel, eine Quelle je Feld, Snapshot-Docstring; Konsistenztest und Snapshot-Test; Integrationstest Service + Store + Pipeline mit Fake-Analyse | AC-PERS-02 | `src/goae/service.py`, `tests/test_store.py` | 4, 5a | < 1,5 h |
| 6 | Gate-Lauf (`python -m pytest -q`, volle Suite inkl. unverändertem `test_architecture.py`), Datenschutz-Checkliste, PR-Nachweise. Im PR zu nennen: neue Laufzeitabhängigkeit auch für die UI (Analyse A3), Snapshot-Entscheidung (A1), JSON-Grenzen (A7), R3, A3, A7, Infra- und Upload-Limit-Folge-Stories | alle | keine Codeänderung | 1–5b | < 0,5 h |

## Testplan
Alle Tests stehen in `tests/test_store.py`, außer dem erweiterten Parameter in
`tests/test_config_and_layout.py`. Sie laufen dank der autouse-Fixture `isolated_store` isoliert.
Testdaten sind synthetisch: kleine Bytes, die `docx` wird im Test erzeugt wie in `test_service.py`.
Marker-Texte (z. B. `MARKER = "Geheim" + "Marker" + "4711"`) und Test-Passwörter werden zur Laufzeit
zusammengesetzt. Roundtrip-Tests vergleichen `created_at` nicht exakt. Sie prüfen nur, dass es eine naive
`datetime` innerhalb des Testzeitfensters in UTC ist (Analyse A6).

| AC-ID | Testname | Art | Task |
|---|---|---|---|
| AC-OPS-02 | test_ac_ops_02_database_url_from_env | unit | 1 |
| AC-OPS-02 | test_ac_ops_02_default_url_is_sqlite_file_in_storage_dir | unit | 1 |
| AC-OPS-02 | test_ac_ops_02_postgres_url_passed_through_unchanged (nur `config.database_url()` und `sqlalchemy.engine.make_url`, keine Verbindung) | unit | 1 |
| AC-OPS-02 | test_ac_ops_02_sqlalchemy_pinned_in_requirements (Zeile `SQLAlchemy==2.1.10` vorhanden, jede Zeile einzeln parsebar, kein `pytestSQLAlchemy`) | unit | 1 |
| AC-OPS-02 | test_ac_ops_02_store_uses_configured_url (andere tmp-SQLite-URL per Env; die Datei entsteht genau dort) | unit | 2 |
| AC-OPS-02 | test_ac_ops_02_store_code_has_no_hardwired_db_or_sqlite_sql (AST, ohne Docstrings und Kommentare: kein String mit "sqlite", keine Aufrufe von `text`/`exec_driver_sql`, `create_engine` nur mit dem Ergebnis von `config.database_url()`) | unit | 2 |
| AC-OPS-02 | test_ac_ops_02_database_url_password_not_in_errors_or_logs (`GOAE_DATABASE_URL="postgresql+goaefakedriver://u:" + pw + "@localhost/db"`, pw zur Laufzeit; `StoreConfigError`, pw nicht in `str(exc)`/`repr(exc)`/`caplog`, `__cause__` und `__context__` sind `None`) | unit | 2 |
| AC-OPS-03 | test_ac_ops_03_storage_dir_from_env (resolved) | unit | 1 |
| AC-OPS-03 | test_ac_ops_03_default_storage_dir_is_root_var (monkeypatch `goae.config.ROOT` auf tmp_path, delenv) | unit | 1 |
| AC-OPS-03 | test_ac_ops_03_var_is_gitignored (liest `.gitignore`) | unit | 1 |
| AC-OPS-03 | test_ac_ops_03_store_takes_paths_only_from_config (AST: kein `__file__`, kein `os.environ`/`getenv`, keine String-Literale `"/data"` oder `"var"` in `store.py`) | unit | 2 |
| AC-OPS-03 | test_ac_ops_03_import_creates_no_files (Subprozess `sys.executable -c ...` mit `PYTHONPATH=src` und `GOAE_STORAGE_DIR` auf ein nicht existierendes tmp-Verzeichnis. Das Skript ersetzt vor dem Import `dotenv.load_dotenv` durch eine No-op und importiert dann `goae.config`, `goae.core.store` und `goae.service`. Danach existiert das tmp-Verzeichnis nicht, und `ROOT/var` ist nicht neu entstanden: Existenz vorher/nachher verglichen.) | unit | 2 |
| AC-OPS-03 | test_ac_ops_03_documents_and_db_live_under_storage_dir | unit | 3 |
| (kein AC, bestehender Test erweitert) | test_core_modules_import_without_streamlit[goae.core.store] | unit | 2 |
| AC-PERS-01 | test_ac_pers_01_document_file_named_by_sha256 | unit | 3 |
| AC-PERS-01 | test_ac_pers_01_same_document_twice_one_file_two_ids_same_checksum (genau eine Datei, zwei verschiedene IDs, gleiche `sha256`, beide per ID ladbar mit ihrem jeweiligen Originalnamen) | unit | 3 |
| AC-PERS-01 | test_ac_pers_01_db_row_has_checksum_name_size_not_content (Spalten von `documents`; die Inhalts-Bytes kommen in der DB-Datei nicht vor) | unit | 3 |
| AC-PERS-01 | test_ac_pers_01_corrupted_existing_file_is_repaired_on_store (Datei überschreiben, erneut speichern, wieder die richtige Prüfsumme, keine Temp-Datei bleibt übrig) | unit | 3 |
| AC-PERS-01 | test_ac_pers_01_load_detects_corrupted_file_without_content_in_error | unit | 3 |
| AC-PERS-01 | test_ac_pers_01_service_store_and_load_document_roundtrip (`service.store_document` → `service.load_document` liefert `name`, `text`, `raw_bytes`, `document_id`) | unit | 5a |
| AC-SEC-05 | test_ac_sec_05_engine_created_with_hide_parameters (`engine.hide_parameters is True`, `not engine.echo`; in 2.1.10 ist `echo` ohne Angabe `None`, Analyse A4) | unit | 2 |
| AC-SEC-05 | test_ac_sec_05_traversal_name_stays_inside_storage_dir (`../x.docx`, `..\\x.docx`, `/tmp/x.docx`, `C:\\x.docx`) | unit | 3 |
| AC-SEC-05 | test_ac_sec_05_document_loaded_only_by_id (Laden per Originalname oder pfadartigem String ergibt `DocumentNotFound`; der übergebene Wert steht nicht im Fehlertext) | unit | 3 |
| AC-SEC-05 | test_ac_sec_05_invalid_id_rejected_before_any_access (ungültige IDs wie `../x`, Großbuchstaben, 31/33 Zeichen; DB-Session und Dateizugriff per monkeypatch mitgeschnitten: kein Zugriff, Fehlertext ohne den Wert) | unit | 3 |
| AC-SEC-05 | test_ac_sec_05_manipulated_checksum_entry_rejected_without_path_access (`sha256`-Zeile per ORM auf `../../x` setzen, Köderdatei am Zielort, `Path.open`/`Path.read_bytes` mitgeschnitten: `DocumentCorrupt`, kein Zugriff, Köderinhalt nicht im Fehler) | unit | 3 |
| AC-SEC-05 | test_ac_sec_05_errors_name_only_id_or_checksum (keine Bytes und kein Name in Fehlertexten) | unit | 3 |
| AC-SEC-05 | test_ac_sec_05_db_errors_hide_parameters (zwei Fälle: `store._new_id` konstant, zweites `put_document` mit Name-Marker bzw. zweites `put_analysis` mit Payload-Marker erzeugt einen Primärschlüssel-Konflikt. Erwartet `StoreWriteError` (Unterklasse von `StoreError`), `__cause__ is None`, `__context__ is None`, kein Attribut `params`, Marker weder in `str(exc)`, `repr(exc)`, `vars(exc)` noch in `caplog`) | unit | 4 |
| AC-SEC-05 | test_ac_sec_05_service_load_document_only_by_id (`service.load_document` mit Originalnamen ergibt `DocumentNotFound`, Name nicht im Fehler) | unit | 5a |
| AC-PERS-02 | test_ac_pers_02_store_analysis_roundtrip_after_new_connection (`store.reset()` zwischen Speichern und Laden; Payload und Versionen/Modell identisch, `created_at` nur normalisiert geprüft) | unit | 4 |
| AC-PERS-02 | test_ac_pers_02_save_analysis_for_unknown_document_fails_with_id_only | unit | 4 |
| AC-PERS-02 | test_ac_pers_02_proposals_keep_valid_and_rejected_status | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_loaded_proposals_match_revalidation (echtes Service-Ergebnis aus `analyze_document` mit Fake-Analyse, ein gültiger und ein verworfener Vorschlag; speichern, `store.reset()`, laden. Erwartet `load_analysis()["proposals"] == validate_avb_updates(loaded["text"], loaded["updates"])`, und `split_proposals(loaded)` ergibt dieselbe Aufteilung gültig/verworfen wie der Snapshot) | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_load_analysis_returns_snapshot_without_revalidation (gespeicherte Flags weichen bewusst von einer Neuvalidierung ab. Belegt nur, dass `load_analysis` genau die gespeicherten Flags liefert und nicht neu validiert. Zusätzlich dokumentiert per Assert: `split_proposals(loaded)` folgt der Neuvalidierung, so wie in der Entscheidung oben festgelegt) | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_versions_and_model_from_columns_only (Payload enthält keine `version_old`/`version_new`/`model`; die geladenen Werte entsprechen den Spalten) | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_payload_has_no_text_and_no_raw_bytes | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_serialization_error_names_only_key (a: nicht serialisierbares Objekt mit Marker-Text; b: `float("nan")` unter einem Schlüssel. Beide Male `ValueError` mit dem Schlüssel und ohne Marker/Wert, `__cause__` und `__context__` sind `None`) | unit | 5b |
| AC-PERS-02 | test_ac_pers_02_service_analyze_store_save_reload_equals_original (Fake-Analyse wie in `test_service.py` → `store_document` → `save_analysis` → `store.reset()` → `load_analysis` == Original inkl. `proposals`, `requirements`, `usage`, Versionen und Modell, ohne `created_at`; `split_proposals` liefert dieselbe Aufteilung) | integration | 5b |

### Abdeckung je AC-ID (Selbstprüfung)
| AC-ID | Tasks | Tests | Abdeckung |
|---|---|---|---|
| AC-OPS-02 | 1, 2 | 7 | vollständig (PostgreSQL nur über URL-Auswahl, A6) |
| AC-OPS-03 | 1, 2, 3 | 6 | **teilweise belegt:** Container-Teil (`/data` auf eingehängtem Volume) nur über Konfiguration, siehe Infra-Folge-Story |
| AC-PERS-01 | 3, 5a | 6 | vollständig (Auslegung der Doppel-Speicherung: A3) |
| AC-SEC-05 | 2, 3, 4, 5a | 9 | **teilweise:** Laden nur über ID und Pfadsicherheit belegt; der Organisationsbezug folgt mit der Mandanten-/SSO-Story (A7) |
| AC-PERS-02 | 4, 5b | 10 | vollständig (Snapshot-Entscheidung siehe oben) |

Jeder Task nennt nur AC-IDs, zu denen er mindestens einen Test liefert, und jede AC-ID hat mindestens
einen Task und einen Test (geprüft).

### Pflicht-Testarten dieser Story
- [x] Unit-Tests pro AC-ID
- [x] Integrationstest (Pflicht, wenn mehrere Module oder externe Schnittstellen betroffen sind): Service + Store + Pipeline-Validierung (`test_ac_pers_02_service_analyze_store_save_reload_equals_original`)
- [ ] Standard-Feature-Test des Projekts bleibt grün (`feature_test_command`): **nicht konfiguriert** (`feature_test_command = ""` in `storyflow.toml`). Nicht abgehakt.
- [ ] Feature-Test erweitert: nicht nötig, der Hauptablauf für Nutzer ändert sich nicht (UI unverändert)
- [ ] Eval gegen Golden Set: nicht nötig, Prompts, Modell und Pipeline-Logik bleiben unverändert
- Lint: **nicht konfiguriert** (`lint_command = ""` in `storyflow.toml`)
- Datenschutz-Checkliste: **betroffen** (Kundendokumente werden gespeichert), im Review ausfüllen

## Infra-Folge-Story (für den Plattform-Owner, nicht Teil von GO-28)
GO-28 belegt den Container-Teil von AC-OPS-03 nur über die Einstellung. `deploy.yaml`, GitHub-Workflows und
Infrastruktur werden hier **nicht** angefasst (Constitution). Vorschlag für eine eigene Story, die der
Plattform-Owner prüft:
- `GOAE_STORAGE_DIR=/data` in `deploy.yaml` setzen, Azure-Files-Volume unter `/data` einhängen.
- Keine `.env` im Image: `.dockerignore` mit `.env` ergänzen bzw. prüfen. Grund ist R3: `load_env()` lädt
  mit `override=True`, eine `.env` im Image würde Container-Variablen wie `GOAE_STORAGE_DIR` und
  `GOAE_DATABASE_URL` überschreiben.
- Optional `GOAE_DATABASE_URL` aus Key Vault bzw. der Umgebung, sobald PostgreSQL kommt.

## Folge-Story Upload-Limits (Analyse A11)
`service.store_document` ist ein neuer Eingang für Nicht-UI-Aufrufer. Er schreibt Dateien beliebigen Typs
und beliebiger Größe in den Speicherordner. Die Constitution verlangt "Dateityp und Größe begrenzen (Limit
in der Konfiguration, nicht im Code)".
- Vorschlag für eine eigene Story: konfigurierbares Typ- und Größenlimit in `store_document` und im
  Upload der Oberfläche, mit Tests.
- Im PR von GO-28 wird das ausdrücklich als offener Constitution-Punkt aufgeführt.

## Risiken und Annahmen
- **A1 `__all__`:** `test_ac_svc_05_service_all_lists_exactly_the_allowed_names` verlangt
  `set(service.__all__) == UI_ALLOWED_SERVICE_NAMES`. `__all__` ist dort ausdrücklich als "öffentliche
  Schnittstelle für die Oberfläche" definiert.
  - **Plan:** `__all__` und `tests/test_architecture.py` bleiben unverändert. Die Speicherfunktionen sind
    öffentlich (ohne Unterstrich), ein Kommentar an `__all__` erklärt das (GO-28).
  - Die Aufnahme in `__all__` folgt mit der Story, die die Oberfläche anbindet. Dann werden `__all__` und
    `PUBLIC_SERVICE_NAMES` gemeinsam erweitert.
- **A2 SQLAlchemy-Version:** `SQLAlchemy==2.1.10` laut Koordinator, in der Analyse im temporären venv
  verwendet. Die Installation in `.venv-local` ist der erste Schritt von Task 1.
  - Gebaut wird nur gegen die 2.x-API (`DeclarativeBase`, `Mapped`, `mapped_column`, `Session`).
  - Sobald `service.py` `goae.core.store` importiert, braucht auch die Oberfläche SQLAlchemy, obwohl sie
    GO-28 nicht nutzt. Ohne aktualisierte Abhängigkeiten scheitern alle Suiten und der UI-Start (Analyse
    A3). Im PR steht das deutlich als neue Laufzeitabhängigkeit.
- **A3 Dedupe:** Zweimal dasselbe Dokument ergibt eine Datei, aber zwei Zeilen und zwei IDs mit
  derselben Prüfsumme und je eigenem Originalnamen. `sha256` ist nicht unique. Diese Auslegung von "eine
  Datei und denselben Prüfsummen-Verweis" steht im PR.
- **A4 IDs** sind uuid4-hex-Strings, vor jedem Zugriff gegen `^[0-9a-f]{32}$` geprüft. Sie sind nicht
  erratbar, portabel für PostgreSQL und gehen nie in einen Pfad.
- **A5 "vollständig wieder laden":** `load_analysis` liefert dieselbe Dict-Form wie `analyze_document`.
  `proposals` sind ein Snapshot (Entscheidung oben). `text` wird aus dem gespeicherten Dokument neu
  extrahiert. Zu den JSON-Grenzen siehe service.py (Analyse A7).
- **A6 PostgreSQL** ist nur per Design abgedeckt: ORM ohne eigenes SQL, `sqlalchemy.JSON`,
  `allow_nan=False`, naive UTC-Zeiten, Test der URL-Auswahl. Einen echten Postgres-Test und einen Treiber
  gibt es nicht (D4: SQLite jetzt, PostgreSQL später).
- **A7 AC-SEC-05 Teilabdeckung:** Belegt sind Laden nur über ID und Pfadsicherheit. Den Bezug auf die
  eigene Organisation gibt es noch nicht, er folgt mit der Mandanten-/SSO-Story. Das steht im PR.
- **A8 Speichern aus der Oberfläche (Analyse A8):** Die Oberfläche entfernt `proposals` aus dem Ergebnis
  (`app.py:794`), bevor sie es im Sitzungsspeicher ablegt. Bei `.doc`-Uploads arbeitet sie mit dem
  konvertierten `.docx` (`app.py:728`).
  - In GO-28 ruft die Oberfläche `save_analysis` nicht auf (Nicht-Ziel).
  - Die UI-Folgestory muss das konvertierte `.docx` speichern und `save_analysis` ein Ergebnis mit
    `proposals` übergeben.
  - Heute ergibt ein fehlendes `proposals` beim Speichern einen Fehler, der nur den Schlüssel nennt
    (Serialisierungspfad). Ein eigener Test dafür folgt mit der UI-Story. Hinweis im PR.
- **A9 Engine- und Verbindungsfehler (Analyse A10):** Die Übersetzung an der Modulgrenze kapselt Erzeugen
  der Engine, `create_all` und den ersten Connect gemeinsam (`except Exception` → `StoreConfigError`
  außerhalb des `except`). Damit sind auch `ModuleNotFoundError` bei fehlendem Treiber und
  `OperationalError` mit Treibermeldungen (Host, User) abgedeckt.
  - Restrisiko: Der geplante Passwort-Test mit `goaefakedriver` besteht auch ohne eigenen Schutz.
  - Zusätzliche Tests mit `postgresql://u:pw@...` ohne Treiber und mit einer SQLite-URL in einem nicht
    anlegbaren Ordner sind wünschenswert. Sie werden in Task 2 ergänzt, wenn die Zeit reicht, sonst als
    Folgepunkt im PR genannt.
- **R1 Nebenläufigkeit:** Streamlit führt Sitzungen in Threads aus, SQLite erlaubt nur einen Schreiber
  zur Zeit.
  - Gegenmaßnahmen: kurze Sessions pro Aufruf (`with Session(engine) as s, s.begin():`), keine geteilte
    Session, SQLAlchemy-Default-Pooling ohne SQLite-Optionen im Code (AC-OPS-02).
  - Dateischreiben über `mkstemp` + `os.replace` ist bei gleichzeitigem Speichern desselben Dokuments
    unkritisch.
  - Unter Last ist "database is locked" möglich (als `StoreWriteError`). Das ist für den Prototyp
    akzeptiert und mit PostgreSQL erledigt.
- **R2 Windows-Pfade:** Die SQLite-URL wird mit `as_posix()` gebaut (`sqlite:///C:/...`). Unterordner und
  Dateinamen bestehen nur aus Hex-Zeichen. `os.replace` kann unter Windows fehlschlagen, wenn ein
  Virenscanner die Zieldatei hält. Dann bleibt keine Temp-Datei liegen (`finally`), und der Fehler nennt
  nur die Prüfsumme.
- **R3 `.env` mit `override=True`:** `config.load_env()` überschreibt beim Import Umgebungsvariablen aus
  einer `.env`. Das ist bestehendes Verhalten, `load_env` bleibt unverändert.
  - Erwähnt wird das im PR und in der Infra-Folge-Story.
  - Die autouse-Fixture setzt die Variablen nach dem Import per `monkeypatch`. Der Subprozess-Test
    schaltet `load_dotenv` ab.
- **R4 Import ohne Seiteneffekte:** `config.py` und `store.py` legen beim Import keine Ordner oder
  Dateien an. Bestehende Seiteneffekte (`load_env()`) bleiben, wie sie sind.
- **R5 Datenschutz:** Gespeicherte Dokumente und die Payload (`updates` enthalten Zitate aus dem
  Dokument) sind Kundeninhalte. Sie liegen nur im Speicherordner (Container: `/data`).
  - In Logs, Fehlermeldungen und Exceptions stehen nur ID, Prüfsumme, Größe und Status, nicht der
    Originalname und nicht die Datenbank-URL. Eigene Fehler haben weder Cause noch Context.
  - Tests nutzen nur synthetische Inhalte unter `tmp_path`.
  - Aufbewahrung und Löschung (Hub #6) und Verschlüsselung (GO-37) sind nicht Teil dieser Story.
  - Die Checklisten-Punkte "Zugriff nur nach SSO" und "Daten verlassen die Plattform nur Richtung
    Modell-Endpunkt" ändern sich nicht.
- **R6 Kein Typ- oder Größenlimit beim Speichern:** Siehe "Folge-Story Upload-Limits" (Analyse A11).
- **R7 Schema ohne Migrationen:** `create_all` legt nur fehlende Tabellen an. Spätere Schemaänderungen
  brauchen GO-29.
- **R8 Änderungen an `ValidatedUpdate`/`Requirement`:** Neue Pflichtfelder oder Umbenennungen brechen
  `Klasse(**d)` für ältere Payloads. Eine Versionierung oder Migration der Payload gehört zu GO-29. Bis
  dahin gilt: Neue Felder an den Dataclasses nur mit Default.
- **R9 Snapshot und Neuvalidierung:** Ändert sich später die Validierungslogik, unterscheiden sich
  Snapshot und neu validierter Stand bei alten Analysen. Maßgeblich für nachgelagerte Funktionen ist der
  neu validierte Stand (Entscheidung oben).
- `goae_versions.db` und `core/db.py` bleiben unverändert. Die neue Datenbank ist eine eigene Datei bzw.
  URL.

## Plan-Review (nur Standard)
Unabhängiges Plan-Review: 0 blocker, 2 major, 11 minor. Alle Befunde sind eingearbeitet.

| # | Befund | Schwere | Umsetzung im Plan |
|---|---|---|---|
| 1 | Gebundene Parameter (Originalname, Payload) können in SQLAlchemy-Exceptions landen | major | `create_engine(url, hide_parameters=True)`; `_new_id` für erzwungene Konflikte; Tests `test_ac_sec_05_engine_created_with_hide_parameters` (Task 2) und `test_ac_sec_05_db_errors_hide_parameters` (Task 4); nach der Analyse zusätzlich Übersetzung in `StoreError` ohne Cause und Context |
| 2 | Container-Teil von AC-OPS-03 (`/data`-Volume) in GO-28 nicht belegbar | major | AC-OPS-03 als "teilweise belegt" gekennzeichnet; Abschnitt "Infra-Folge-Story" für den Plattform-Owner; `deploy.yaml` unangetastet |
| 3 | `__all__` vs. Architekturtest | minor | A1 beibehalten; Kommentar an `__all__` in `service.py` (Task 5a); `test_architecture.py` unverändert |
| 4 | Doppel-Speicherung unscharf getestet | minor | `test_ac_pers_01_same_document_twice_one_file_two_ids_same_checksum`; Auslegung A3 im PR |
| 5 | Beschädigte vorhandene Datei wird nicht repariert, Temp-Datei-Handling | minor | Prüfsumme der vorhandenen Datei prüfen, bei Abweichung `os.replace`; `tempfile.mkstemp(dir=...)` + `finally`; `test_ac_pers_01_corrupted_existing_file_is_repaired_on_store` |
| 6 | Manipulierter `sha256`-Eintrag; Organisationsbezug von AC-SEC-05 | minor | Formatprüfung vor jedem Dateizugriff; `test_ac_sec_05_manipulated_checksum_entry_rejected_without_path_access`; Teilabdeckung A7 |
| 7 | Gespeicherte `valid`-Flags und doppelte Quellen für Versionen/Modell | minor | Snapshot ohne Neuvalidierung (nach der Analyse präzisiert, siehe Entscheidung); Versionen und Modell nur aus Spalten; `test_ac_pers_02_load_analysis_returns_snapshot_without_revalidation`, `test_ac_pers_02_versions_and_model_from_columns_only` |
| 8 | Serialisierungsfehler ohne Test | minor | `test_ac_pers_02_serialization_error_names_only_key` |
| 9 | Statische Tests treffen Kommentare/Docstrings; fehlende Prüfung von Umgebung und Pfad-Literalen | minor | AST-basierte Tests nur auf Code; zusätzlich kein `os.environ`/`getenv`, keine `"/data"`/`"var"`-Literale in `store.py` |
| 10 | Import-Test anfällig für `.env` | minor | Subprozess mit `sys.executable`, `PYTHONPATH=src`, `load_dotenv` abgeschaltet, `ROOT/var` vorher/nachher verglichen; R3 im PR und in der Infra-Story |
| 11 | DB-URL (Passwort) in Logs/Fehlern | minor | URL nie loggen; `StoreConfigError` höchstens mit `render_as_string(hide_password=True)`; `test_ac_ops_02_database_url_password_not_in_errors_or_logs` |
| 12 | Testzuordnung, Task-Abhängigkeiten, "Tests zuerst", Task 5 zu groß | minor | Spalte "Task" im Testplan, AC-IDs der Tasks passend zu ihren Tests; Spalte "Abhängig von"; Task 5 in 5a/5b geteilt; Abdeckungstabelle je AC-ID |
| 13 | Docstring `load_document`, `resolve()`, Dataclass-Änderungen | minor | Docstring "nur .docx"; `storage_dir()` mit `resolve()`; Risiko R8 (GO-29) |

## Analyse (nur Standard)
Befunde stehen in `analysis.json` (`analysis.py show GO-28`): 0 kritisch, 1 hoch, 11 niedrig.

| Befund | Schwere | Umgang im Plan |
|---|---|---|
| A1 | hoch | Entscheidung "Prüfstatus beim Laden": `proposals` als Snapshot, nachgelagerte Funktionen validieren bewusst neu, `split_proposals` unverändert. Konsistenztest `test_ac_pers_02_loaded_proposals_match_revalidation`; der Flags-Test belegt nur "keine Neuvalidierung in `load_analysis`"; Risiko R9; Hinweis im Docstring und im PR |
| A2 | niedrig | Task 1: Zeile vor `pytest` einfügen, Zeilenumbruch am Dateiende sicherstellen; `test_ac_ops_02_sqlalchemy_pinned_in_requirements` |
| A3 | niedrig | Task 1, erster Schritt: Installation in `.venv-local`; `goae.core.store` in `test_core_modules_import_without_streamlit` (Task 2); neue Laufzeitabhängigkeit der UI im PR (A2 unter Annahmen) |
| A4 | niedrig | Test prüft `not engine.echo` |
| A5 | niedrig | `StoreError`-Klassen an der Modulgrenze, außerhalb des `except` geworfen (kein `__cause__`, kein `__context__`, kein `.params`); Test erweitert |
| A6 | niedrig | `created_at` als naive UTC-Zeit; Roundtrip-Tests vergleichen `created_at` nicht exakt |
| A7 | niedrig | `json.dumps(..., allow_nan=False)`; `asdict`- und JSON-Fehler nur mit Schlüssel; Grenzen (String-Schlüssel, Tupel → Listen, keine NaN) in Docstring und PR; NaN-Fall im Test |
| A8 | niedrig | Unter Annahmen als A8 aufgeführt (UI-Folgestory: `proposals` mitgeben, `.docx` nach Konvertierung speichern) |
| A9 | niedrig | `_check_id` gegen `^[0-9a-f]{32}$` vor jedem Zugriff; ungültige Werte nie im Fehlertext; `test_ac_sec_05_invalid_id_rejected_before_any_access`, `test_ac_sec_05_document_loaded_only_by_id` angepasst |
| A10 | niedrig | Unter Annahmen als A9 aufgeführt (gemeinsame Kapselung von Engine, `create_all` und Connect; Zusatztests optional in Task 2, sonst Folgepunkt im PR) |
| A11 | niedrig | Abschnitt "Folge-Story Upload-Limits"; offener Constitution-Punkt im PR; R6 verweist darauf |
| A12 | niedrig | `isolated_store` als autouse-Fixture in `conftest.py`, mit Begründung |
