---
story: GO-92
title: Paragraphen-Referenzdatei pro Pfad zwischenspeichern
status: ready-for-review # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
mode: express
size: S
labels: []
reviewed_by:
reviewed_at:
---

# GO-92 – Paragraphen-Referenzdatei pro Pfad zwischenspeichern

> Quelle: Ticket-Text beim Aufruf (Jira nicht verbunden, Assignee und Verlinkungen nicht geprüft).

## Ziel
`get_provision_by_topic` liefert für jede Referenzdatei deren eigene Einträge, statt die zuerst
geladene Datei für den ganzen Prozess zu verwenden; die Datei wird dabei weiterhin nur einmal gelesen.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-PROV-01 | Nacheinander mit zwei verschiedenen Pfaden aufgerufen, findet `get_provision_by_topic` jeweils die Einträge der angegebenen Datei; der bisher als `xfail` markierte Test `test_get_provision_by_topic_respects_path_argument` läuft ohne Markierung grün. | Ticket |
| AC-PROV-02 | Wiederholte Aufrufe mit demselben Pfad lesen die Datei nur einmal (auch für verschiedene Themen). | Ticket ("nicht bei jedem Aufruf neu gelesen") |
| AC-PROV-03 | Aufrufe ohne Pfad (UI, `goae_basis_labels`) verhalten sich unverändert: Sie nutzen `GENERAL_PROVISIONS_PATH`, ein unbekanntes Thema liefert `None`. | Ableitung aus dem Ticket (keine Regression) |
| AC-PROV-04 | Der Zwischenspeicher gilt pro aufgelöstem Pfad: Dieselbe Datei, einmal relativ und einmal absolut angegeben, wird nur einmal gelesen und liefert dieselben Einträge. | Intent Owner am Build-Gate (15.12.2026) |

## Nicht-Ziele
- Kein Neuladen, wenn sich eine Datei während des Prozesses ändert (Referenzdatei ändert sich selten)
- Keine Änderung an `build_general_provisions_summary` (liest bei jedem Aufruf, ist nicht betroffen)
- Keine Änderung an UI, Prompts oder Pipeline

## Betroffene Dateien
- `src/goae/avb/avb_updater.py` (`_GENERAL_PROVISIONS_CACHE`, `get_provision_by_topic`)
- `tests/test_avb_updater.py`
- `tests/conftest.py` (Fixture `fresh_provisions_cache` setzt den Cache heute auf `None`; muss zum neuen Cache passen)

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [ ] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [ ] Secrets oder Konfiguration
- [ ] LLM-Prompts, Modell oder Pipeline
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Depends on: keine
- Annahme: Die AC-IDs AC-PROV-01 bis 03 stehen nur in der Spec, nicht im Szenarienkatalog
  (technischer Fehler, keine fachliche Anforderung). Bestätigung beim Build-Gate.

## Offene Fragen an den Intent Owner
- keine
