---
story: GO-4
title: Analyse, Prüfung und Export der AVB-Pipeline in eine Service-Schicht ohne Streamlit
status: reviewed # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
mode: standard           # --standard durch den Menschen gesetzt
size: M
labels: [stage-2]
reviewed_by: Franziska Hirzinger            # Intent Owner (trägt der Mensch ein)
reviewed_at: 14.12.2026
---

# GO-4 – Analyse, Prüfung und Export in eine Service-Schicht

> Quelle: Ticket-Text und Klärungen des Intent Owners beim Aufruf (Jira nicht verbunden,
> Assignee und Verlinkungen deshalb nicht geprüft).

## Ziel
Das Team kann Analyse, Prüfung und Export der AVB-Pipeline ohne Oberfläche aufrufen und
testen; die Streamlit-App nutzt dafür denselben Service.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-SVC-01 | Der Service (`goae.service`) lässt sich ohne Streamlit importieren und ausführen: Ein Test sperrt den Import von `streamlit` und führt Analyse, Prüfung und Export mit einer Fake-Analyse aus. | Ticket ("läuft ohne Streamlit") |
| AC-SVC-02 | Die Analyse über den Service liefert pro Dokument die Vorschläge der Analyse und markiert jeden als gültig oder verworfen (deterministische Validierung); ein ausgedachtes Zitat wird verworfen. | Ticket ("automatisierte Tests") |
| AC-SVC-03 | Die Prüfungen über den Service liefern pro Dokument die Abdeckungsprüfung (genannte, aber nicht adressierte Ziffern) und, wenn Kundenvorgaben aktiv sind, die Vorgabenprüfung (verwendete Vorgaben, Widersprüche zur neuen GoÄ). | Ticket, Interview |
| AC-SVC-04 | Der Export über den Service erzeugt für die ausgewählten Vorschläge die Word-Dateien (Änderungsverfolgung, stiltreu bereinigt, stiltreu markiert) und das Änderungsprotokoll; jede Datei lässt sich mit `python-docx` öffnen und enthält die neue Formulierung bzw. den Klauselbezug. | Ticket ("automatisierte Tests") |
| AC-SVC-05 | Architekturtest: Die Oberfläche (`goae.ui`) importiert Analyse-, Validierungs-, Prüf- und Exportfunktionen der AVB-Pipeline nicht mehr direkt aus `goae.avb`, sondern nur über `goae.service`. | Ticket ("einziger Weg zur Logik") |
| AC-SVC-06 | Der Service wertet ein Golden-Test-Set aus: pro Fall bestanden/nicht bestanden mit Gründen (Mindest-/Höchstzahl Vorschläge, erwartete Themen, Faktenwidersprüche) und eine Summe (bestanden, Kosten, Dauer). Fehlt ein Referenzdokument, wird der Fall als nicht ladbar gemeldet und die übrigen Fälle laufen weiter. | Interview |

## Nicht-Ziele
- Keine HTTP-API, kein Web-Framework (Klärung Intent Owner: Python-Schicht)
- Richtlinien-Ansicht und Diff Checker bleiben unverändert (Klärung Intent Owner)
- Keine Änderung am Modellzugang und keine zentrale Client-Factory (offene Entscheidung
  "Modellzugang"); die Analysefunktion ist im Service nur austauschbar, damit Tests ein
  Fake nutzen können
- Kein geändertes Verhalten der Oberfläche; Prompts und Logging bleiben, wie sie sind
- `.doc`-Konvertierung bleibt in der Oberfläche (Interview); der Service arbeitet mit `.docx`-Bytes und Text
- Skill-Check: Team-Entscheidung im Ticket, kein Code-Kriterium (Klärung Intent Owner)

## Betroffene Dateien
- `src/goae/service.py` (neu)
- `src/goae/ui/app.py`
- `tests/test_service.py` (neu)
- `tests/test_architecture.py` (neu)
- `docs/acceptance-scenarios.md` (neuer Abschnitt SVC mit AC-SVC-01 bis 06)

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [x] Kundendokumente (der Verarbeitungsweg der AVB-Dokumente zieht um; Inhalte und Logging unverändert)
- [ ] Authentifizierung oder Rechte
- [ ] Secrets oder Konfiguration
- [x] LLM-Prompts, Modell oder Pipeline (Ablauf der Pipeline, Prompts unverändert)
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Depends on: keine (laut Ticket)
- Berührt die offene Entscheidung "Modellzugang" nicht, solange der Modell-Client
  unverändert bleibt (siehe Nicht-Ziele)
- Team-Aufgabe außerhalb des Codes: Skill-Check im Ticket dokumentieren

## Interview mit dem Intent Owner (14.12.2026)
- AC-IDs: neue IDs AC-SVC-01 bis 06, zusätzlich als Abschnitt SVC im Katalog
- Vorgabenprüfung der Ergebnisse gehört in den Service (das Änderungsprotokoll braucht sie)
- Golden-Test-Set-Auswertung kommt in den Service, `.doc`-Konvertierung bleibt in der Oberfläche
- Modell: Analysefunktion im Service austauschbar, Modellzugang unverändert

## Offene Fragen an den Intent Owner
- keine

Größe: M (obere Grenze, sechs Kriterien). Wird es beim Plan größer, schlage ich einen Schnitt vor.
