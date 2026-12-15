---
story: GO-93
title: Testlücken beim Referenzdatei-Cache schließen
status: ready-for-review # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
mode: express
size: S
labels: []
reviewed_by:
reviewed_at:
---

# GO-93 – Testlücken beim Referenzdatei-Cache schließen

> Quelle: Vorgabe von Franziska Hirzinger im Chat (15.12.2026), abgeleitet aus den minor-Befunden des
> Test-Reviews zu GO-92 (PR #7). Jira nicht verbunden, Assignee und Verlinkungen nicht geprüft.

## Ziel
Das Team kann sich darauf verlassen, dass der Cache von `get_provision_by_topic` (GO-92) auch in den
Randfällen richtig arbeitet, die das Review zu GO-92 als ungetestet gemeldet hat.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-PROV-05 | Zwei Dateien mit gleichem Namen in verschiedenen Ordnern liefern jeweils ihre eigenen Einträge, und der Cache hält zwei Einträge. | Test-Review GO-92, Befund 1 |
| AC-PROV-06 | Fehlt die Datei, löst `get_provision_by_topic` `FileNotFoundError` aus und legt nichts im Cache ab; wird die Datei danach angelegt, liefert der nächste Aufruf ihre Einträge. | Test-Review GO-92, Befund 3 |
| AC-PROV-07 | Eine Datei, einmal direkt und einmal über einen Symlink angegeben, wird nur einmal gelesen und belegt genau einen Cache-Eintrag. Wo Symlinks nicht angelegt werden können (z. B. Windows ohne Rechte), wird der Test mit Begründung übersprungen. | Test-Review GO-92, Befund 2 |

## Nicht-Ziele
- Keine Änderung an `src/goae/avb/avb_updater.py`, solange die neuen Tests ohne Änderung grün sind.
  Deckt ein Test einen echten Fehler auf, anhalten und den Menschen fragen.
- Kein Neuladen bei Dateiänderung (wie GO-92)

## Betroffene Dateien
- `tests/test_avb_updater.py`

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [ ] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [ ] Secrets oder Konfiguration
- [ ] LLM-Prompts, Modell oder Pipeline
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Depends on: GO-92 (gemergt, PR #7)
- Annahme: AC-PROV-05 bis 07 stehen nur in der Spec, nicht im Szenarienkatalog (technische Absicherung).
- Hinweis: Das Verhalten ist schon umgesetzt. Die Tests sind daher vermutlich sofort grün; "rot gesehen"
  wird per Mutation am Produktionscode belegt (danach vollständig zurückgesetzt).

## Offene Fragen an den Intent Owner
- keine
