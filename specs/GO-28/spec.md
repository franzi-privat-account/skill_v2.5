---
story: GO-28
title: Speicher-Grundlage für Dokumente und Analyseergebnisse
status: reviewed # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
mode: standard
size: M
labels: [stage-2, bf2-16]
reviewed_by: Franziska Hirzinger
reviewed_at: 15.12.2026
---

# GO-28 – Speicher-Grundlage für Dokumente und Analyseergebnisse

> Quelle: Jira-Text von GO-28 ("[BF2.16] Define the data model and persist business objects", Child Work Item
> von Epic GO-4), im Chat eingefügt, und Vorgaben von Franziska Hirzinger (15.12.2026): Umfang auf die heute
> vorhandene Pipeline eingegrenzt, "library blocks" entfallen. Jira nicht verbunden, Assignee und
> Verlinkungen nicht geprüft. Vorgangstyp vom Menschen bestätigt: Story (Child Work Item von GO-4).

## Ziel
Das Team kann Dokumente und Analyseergebnisse der vorhandenen Pipeline dauerhaft speichern und wieder laden,
statt sie nur im Sitzungsspeicher der Oberfläche zu halten; spätere Stories speichern ihre eigenen Objekte
(Fall, Entscheidung, Kommentar …) auf derselben Grundlage.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-OPS-02 | Die Datenbank kommt aus einer Einstellung (Datenbank-URL, z. B. `GOAE_DATABASE_URL`) und wird über SQLAlchemy angesprochen. Ohne Einstellung wird eine SQLite-Datei im Speicherordner verwendet; der Code enthält keine fest verdrahtete Datenbank und kein SQLite-spezifisches SQL. | Testkatalog, Ticket ("persistent"), Interview |
| AC-PERS-01 | Ein Dokument wird beim Speichern einmal im Dokumentenspeicher abgelegt, benannt nach seiner SHA-256-Prüfsumme; dasselbe Dokument zweimal gespeichert ergibt eine Datei und denselben Prüfsummen-Verweis. Der Datenbankeintrag enthält Prüfsumme, Originalname und Größe, nicht den Inhalt. | Ticket ("stored separately and referenced by checksum") |
| AC-SEC-05 | Gespeicherte Dokumente werden nur über ihre ID geladen; der Originalname wird nie als Pfad verwendet (ein Name wie `../x.docx` landet nicht außerhalb des Speicherordners). | Testkatalog |
| AC-PERS-02 | Ein Analyseergebnis des Service (Vorschläge mit Prüfstatus gültig/verworfen, GoÄ-Versionen, Modell, Verbrauch) wird zum Dokument gespeichert und lässt sich über eine neue Verbindung (wie nach einem Neustart) vollständig wieder laden. | Ticket ("all business objects are persistent", eingegrenzt) |
| AC-OPS-03 | Der Speicherordner (Datenbank und Dokumente) kommt aus einer Einstellung (z. B. `GOAE_STORAGE_DIR`; im Container `/data` auf einem eingehängten Volume). Ohne Einstellung liegt er im Projektordner unter `var/`, der nicht ins Repo gelangt. Pfade kommen aus `goae.config`. | Testkatalog, Constitution ("Speicherung nur unter /data"), Interview |

## Nicht-Ziele
- Kein Datenmodell für Fälle, Pakete, Entscheidungen, Kommentare: jede spätere Story speichert ihre Objekte selbst
- "Library blocks" entfallen (Vorgabe Intent Owner)
- Keine Migrationen (GO-29), kein Backup (GO-30), keine Verschlüsselung (GO-37)
- Kriterium "keine Geschäftsdaten in Log-Dateien" (`logs/llm_calls.jsonl`) gehört zu GO-36 und der offenen Entscheidung D6
- Keine Änderung an der Oberfläche: Sie speichert noch nicht mit und zeigt keine gespeicherten Analysen (Interview)
- Keine Änderung an Prompts, Modell oder Validierungslogik
- Die bestehende GoÄ-Versionen-Datenbank (`goae_versions.db`, `core/db.py`) bleibt unverändert

## Betroffene Dateien
- `src/goae/config.py` (Einstellungen für Speicherordner und Datenbank-URL)
- `src/goae/service.py` (Speichern und Laden über den Service)
- `src/goae/core/store.py` (neu)
- `tests/test_store.py` (neu)
- `tests/conftest.py` (Fixture für einen isolierten Speicher unter `tmp_path`)
- `requirements.txt` (neue Abhängigkeit SQLAlchemy, feste Version)
- `.gitignore` (`var/` ausschließen)

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [x] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [x] Secrets oder Konfiguration
- [ ] LLM-Prompts, Modell oder Pipeline
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Depends on: GO-26 (Service-Schicht, umgesetzt im Lauf "GO-4", PR #3)
- Entschieden (Testkatalog D4): SQLite jetzt, PostgreSQL später
- Annahme: AC-PERS-01 und AC-PERS-02 stehen nur in der Spec; AC-OPS-02, AC-OPS-03 und AC-SEC-05 stammen aus dem Testkatalog
- Entschieden (Intent Owner, Interview 15.12.2026): Speichern von Kundendokumenten ist laut Entscheidungs-Hub erlaubt.
- Entschieden (Interview): Datenbankzugriff über SQLAlchemy (neue Abhängigkeit).
- Entschieden (Interview): Speicherordner per Einstellung; ohne Einstellung `var/` im Projektordner, im Container `/data`.
- Entschieden (Interview): Nur Service; die Oberfläche speichert in GO-28 noch nicht mit.

## Offene Fragen an den Intent Owner
- keine (Interview beantwortet)
