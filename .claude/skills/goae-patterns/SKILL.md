---
name: goae-patterns
description: Lösungsmuster im GoÄ-Repo (Layout src/goae, Modell-Client, Validierung, Word-Export, Konfiguration, Tests). Laden beim Planen, Bauen oder Reviewen von Code in diesem Repo.
---

# GoÄ – Patterns (ENTWURF v0.2.3, am echten Code geprüft, Stand 09.12.2026)

Das Team prüft und korrigiert diese Datei. Alle Pfade stammen aus dem Repo.

## Layout
- Paket `src/goae/` mit `avb/` (Pipeline), `core/` (db, parser, llm_logger, doc_convert),
  `ui/` (Streamlit), `data/` (SQLite-DB, JSON), `config.py`.
- Tests unter `tests/`, Konfiguration in `pyproject.toml` (`pythonpath = ["src"]`, `testpaths`).
- Start lokal: `scripts/start.bat`, Streamlit-Einstieg `src/goae/ui/app.py`.

## Konfiguration und Pfade
- Alle Pfade kommen aus `goae.config` (`ROOT`, `DATA_DIR`, `DB_PATH`, `LOG_DIR` …). Keine
  verstreuten `Path(__file__)`-Konstanten, keine Pfade im Code von Hand zusammensetzen.
- Die `.env` wird in `config.load_env()` gesucht (Projektordner, dann übergeordnete Ordner).

## Modell-Aufrufe
- Aufrufe laufen über `llm_logger.logged_create(client, component, **kwargs)`: Streaming,
  Timeout, Protokollierung inklusive Kosten. Neue Aufrufe immer darüber.
- **Bekannte Schwäche:** Der Client wird an drei Stellen direkt erzeugt
  (`avb_updater.py` zweimal, `avb_requirements.py` einmal, `anthropic.Anthropic(api_key=…)`).
  Für AI Shelf (Modelle über Azure) soll daraus eine zentrale Factory werden.
  Neue Stellen dürfen den Client nicht selbst bauen.
- Modellwahl und Preise stehen in `llm_logger.MODELS`.

## Pipeline (avb)
- Zweistufig: Analyse durch das Modell, danach deterministische Validierung
  (`validate_avb_updates`). Vorschläge gelten erst nach bestandener Validierung.
- Word-Export: Änderungsverfolgung und Kommentare (`python-docx >= 1.2`).
- Das Modell liefert manchmal JSON als Text: `llm_logger.parse_tool_input` repariert das.

## Logging und Datenschutz
- `logs/llm_calls.jsonl` enthält Prompts **mit Dokumentinhalten**. Das ist für lokale
  Entwicklung gedacht und für AI Shelf nicht zulässig (siehe CLAUDE.md). Neue Log-Einträge
  nur mit Metadaten.
- API-Schlüssel nie loggen, nie in der Oberfläche abfragen (aktuell noch in `ui/app.py`).

## Tests
- `python -m pytest -q`. Stand 15.12.2026 (nach GO-92): 302 passed, 1 xfailed (`test_golden_test_set_reference_documents_exist`, Referenzdokumente fehlen im Repo). Die Zahl wächst mit jeder Story; maßgeblich ist der letzte Lauf auf `main`.
- Fixtures in `tests/conftest.py`: `make_db` (isolierte SQLite), `isolated_llm_log`,
  `fresh_provisions_cache`. Kein Test ruft die echte API oder die produktive DB auf.
- Neue Tests tragen die AC-ID aus dem Katalog im Namen:
  `test_ac_sec_04_api_key_not_in_logs`, `test_ac_auth_01_login_with_email_and_password`.
- Testdaten sind synthetisch (`tmp_path`, kleine Texte im Test). Keine echten Kundendokumente.
- **Fake-Schlüssel in Tests** (z. B. für AC-SEC-04 "Schlüssel nicht im Log") zur Laufzeit
  zusammensetzen: `FAKE_KEY = "sk-" + "ant-" + "x" * 30`. Ein ausgeschriebener `sk-ant-…`-Text
  wird vom Storyflow-Hook und vom Secret-Scan zu Recht blockiert.
- Die Tests brauchen die Pakete aus `requirements.txt` (u. a. `anthropic`, `streamlit`).
  Claude Code deshalb aus der aktivierten virtuellen Umgebung starten.
- Feature-Test (Beispiel-AVB → Pipeline mit Fake-Modell → Validierung → Export) fehlt noch.
