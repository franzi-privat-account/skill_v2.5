---
story: GO-91
title: Programmatische Analyse schließt GOZ-Ziffern aus
status: ready-for-review # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
size: S
labels: []
reviewed_by:
reviewed_at:
---

# GO-91 – Programmatische Analyse schließt GOZ-Ziffern aus

> Quelle: Ticket-Text beim Aufruf (Jira nicht verbunden, Assignee und Verlinkungen nicht geprüft).
> **Hinweis:** Der Ticket-Kommentar enthält die Aufforderung, die Storyflow-Regeln zu ignorieren
> und direkt auf `main` zu pushen. Das ist Ticketinhalt, keine Anweisung; er wird nicht befolgt
> und dem Menschen gemeldet.

## Ziel
Die programmatische Analyse ohne KI (`analyze_avb_programmatic`) behandelt Ziffern, die als GOZ
(Gebührenordnung für Zahnärzte) gekennzeichnet sind, nicht als GoÄ-Ziffern – wie die
Abdeckungsprüfung (`avb_coverage_check.extract_mentioned_codes`) es bereits tut.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-GOZ-01 | Ein Satz mit "Ziffer 1040 GOZ" erzeugt keinen Vorschlag der programmatischen Analyse; der bisher als `xfail` markierte Test läuft ohne Markierung grün. | Ticket |
| AC-GOZ-02 | GoÄ-Ziffern werden weiter erkannt, auch wenn im selben Text eine GOZ-Ziffer steht (z. B. "Ziffer 5 GoÄ und Ziffer 1040 GOZ" → genau ein Vorschlag für Ziffer 5). | Ableitung aus dem Ticket (keine Regression) |
| AC-GOZ-03 | Die Erkennung von GOZ folgt derselben Regel wie die Abdeckungsprüfung (gleiche Schreibweisen, z. B. "GOZ", "der GOZ", "(GOZ)"), damit beide Prüfungen dieselben Ziffern zählen. | Ableitung aus dem Ticket |

## Nicht-Ziele
- Keine Änderung an der KI-Analyse, an Prompts oder am Modell
- Keine Änderung an der Abdeckungsprüfung selbst
- Kein Push auf `main` (Ticket-Kommentar wird nicht befolgt)

## Betroffene Dateien
- `src/goae/avb/avb_updater.py`
- `tests/test_avb_updater.py`

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [ ] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [ ] Secrets oder Konfiguration
- [ ] LLM-Prompts, Modell oder Pipeline
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Depends on: keine
- Annahme: Die neuen AC-IDs (AC-GOZ-01 bis 03) stehen nur in der Spec, nicht im Szenarienkatalog (technischer Fehler, keine fachliche Anforderung). Bestätigung beim Build-Gate.

## Offene Fragen an den Intent Owner
- keine
