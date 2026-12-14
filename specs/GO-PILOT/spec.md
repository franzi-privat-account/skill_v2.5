---
story: GO-PILOT
title: API-Key-Feld aus der UI entfernen, Schlüssel aus Key Vault bzw. Umgebung lesen
status: draft
mode: standard
size: S
labels: [S2]
reviewed_by:
reviewed_at:
---

# GO-PILOT – API-Key-Feld entfernen (Beispiel-Spec für den Pilot)

> Beispiel, wie `/storyflow:require` eine Spec anlegt. Key, AC-IDs und Pfade sind
> Platzhalter und werden durch die echte Story aus Jira ersetzt.

## Ziel
Nutzer müssen keinen API-Key mehr eingeben; das Tool bezieht ihn sicher aus der Umgebung.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-PILOT-01 | Die Oberfläche zeigt kein Eingabefeld für einen API-Key. | Jira |
| AC-PILOT-02 | Der Modell-Client liest den Schlüssel aus der Konfiguration (Umgebung / Key Vault). | Jira |
| AC-PILOT-03 | Fehlt der Schlüssel, startet die App mit einer klaren Fehlermeldung ohne Schlüsselinhalt. | Jira |
| AC-PILOT-04 | Der Schlüssel erscheint in keinem Log-Eintrag (entspricht AC-SEC-04 im Katalog). | Katalog |

## Nicht-Ziele
- Kein Wechsel des Modells oder Endpunkts (offene Entscheidung "Modellzugang")
- Keine Anbindung an AI Shelf (Stage S3)

## Betroffene Dateien
- `src/goae/ui/app.py`
- `src/goae/avb/avb_updater.py`
- `src/goae/avb/avb_requirements.py`
- `src/goae/config.py`

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [ ] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [x] Secrets oder Konfiguration
- [x] LLM-Prompts, Modell oder Pipeline (nur Client-Konfiguration)
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Keine Abhängigkeit von offenen Entscheidungen, solange der bestehende Endpunkt bleibt.

## Offene Fragen an den Intent Owner
- Soll lokal weiterhin eine `.env` erlaubt sein? (Vorschlag: ja, nicht eingecheckt)
- Der Katalog sieht in AC-ADMIN-02 ein Schlüsselformular für Admins vor (maskiert, mit Test-Aufruf).
  Gilt das Entfernen des Felds nur für die Streamlit-Oberfläche der Nutzer? Vor der echten Story klären.
