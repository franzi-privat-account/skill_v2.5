# GoÄ Intelligence Layer

Streamlit-Prototyp, der die Reform der Gebührenordnung für Ärzte (GoÄ) für Krankenversicherer nutzbar macht. Das Tool vergleicht die geltende GoÄ mit dem Referentenentwurf und prüft, welche Klauseln in AVB (Allgemeinen Versicherungsbedingungen) deshalb überarbeitet werden müssen.

> **Hinweis:** Demo-Prototyp. Die Ausgaben sind KI-gestützte Vorschläge und **kein Ersatz für eine Rechts-, Fachbereichs- oder Compliance-Prüfung**. Der Referentenentwurf (Stand 15.07.2026) ist nicht geltendes Recht.

## Funktionen

Die App hat drei Ansichten, die oben per Reiter umgeschaltet werden.

### 📑 GoÄ Diff Checker
Vergleicht zwei GoÄ-Versionen aus der lokalen Datenbank (geltende GoÄ 2023 gegen Referentenentwurf 2026).
- Gesamtübersicht der Reform in drei Listen: **geändert**, **gestrichen** und **neu**.
- Ziffer-Suche per Volltext (z. B. „Ultraschall“, „Telemedizin“) oder direkt über die Ziffer.
- Zeilenweiser Diff zwischen alter und neuer Fassung einer Ziffer.
- Ziffer-Editor, um Einträge in der Datenbank manuell zu korrigieren oder zu ergänzen.

### 📏 Richtlinien
Hier laden Sie fachliche Kundenvorgaben aus Fachbereich und Rechtsabteilung hoch (`.docx`, `.txt`, `.md`, `.pdf`).
- Vorgaben mit IDs (z. B. `VG-01 Titel`) werden übernommen. Bei Dokumenten ohne IDs wird jeder Absatz automatisch als `V-01`, `V-02` … nummeriert.
- Die Vorgaben werden auf Richtigkeit gegen die neue GoÄ geprüft (regelbasiert und per KI).
- Ergänzungen aus der Gap-Analyse landen ebenfalls hier. Alle Richtlinien gelten bei der AVB-Anpassung als verbindlich.

### 📄 AVB Update – GoÄ
Das ist der Kern des Tools. Sie laden ein oder mehrere AVB-Dokumente (`.docx`, `.doc`) hoch. Danach läuft diese Pipeline:
1. **Analyse:** Claude liest das gesamte Dokument und schlägt konkrete Klauseländerungen vor. Grundlage sind die Reformunterschiede aus der Datenbank und die aktiven Richtlinien.
2. **Deterministische Prüfung:** Jeder Vorschlag wird per Code kontrolliert, bevor Sie ihn sehen. Existiert das Originalzitat wörtlich im Dokument? Ist der Vorschlag nicht leer oder identisch mit dem Original? Existieren die genannten Ziffern? Wurde jede im Text genannte Ziffer adressiert?
3. **Freigabe durch den Menschen:** Sie sehen die komplette Vorschlagsliste und geben sie frei oder verwerfen einzelne Punkte.
4. **Export:**
   - *Markierte Fassung* als Word-Datei. Das Original bleibt stiltreu erhalten, und die Begründung steht als Word-Kommentar an der jeweiligen Textstelle.
   - *Änderungsprotokoll* mit Begründung, GoÄ-Bezug, angewendeten Kundenvorgaben und Lücken.

Prinzip der Pipeline: **Claude schlägt vor, Code prüft nach.**

### Beispiel-Ablauf
1. Start über `start.bat` (siehe unten) und API-Key hinterlegen.
2. Ansicht **📏 Richtlinien** öffnen und optional ein Vorgabendokument hochladen, z. B. `Beispiel/Vorgaben_Richtlinien_GOAE_Beispiel.docx`.
3. Ansicht **📄 AVB Update – GoÄ** öffnen und eine AVB hochladen, z. B. `Beispiel/Pfefferminzia_AVB.docx`.
4. Analyse starten, Vorschläge prüfen und freigeben.
5. Markierte Fassung und Änderungsprotokoll herunterladen. Vergleichsbeispiele für das Ergebnis liegen ebenfalls in `Beispiel/` (`..._Aenderungsverfolgung.docx`, `..._stiltreu_bereinigt.docx`).

Typischer Fund: Eine Klausel wie „Erstattung im Rahmen der Höchstsätze der GOÄ“ verweist auf den Regelhöchstsatz (2,3-fach). Der Referentenentwurf ersetzt diesen Mechanismus durch feste Gebührensätze und individuell vereinbarte Faktoren. Das Tool markiert die Klausel und schlägt eine Neuformulierung vor.

## Voraussetzungen

| Voraussetzung | Details |
|---|---|
| Betriebssystem | Windows (`start.bat`). Auf macOS/Linux siehe „Manueller Start“. |
| Python | **3.10 oder neuer**, [python.org](https://www.python.org/downloads/). Bei der Installation „Add Python to PATH“ aktivieren. |
| Internetzugang | Für die Paketinstallation beim ersten Start und für die Anthropic-API. |
| Anthropic API-Key | Für alle KI-Funktionen nötig ([console.anthropic.com](https://console.anthropic.com/)). Der Diff Checker funktioniert auch ohne Key. |
| Microsoft Word | Optional, nur für den Upload alter `.doc`-Dateien. Sie werden per COM in `.docx` konvertiert. `.docx` funktioniert ohne Word. |

## Installation und Start

1. Ordner entpacken oder klonen.
2. **API-Key hinterlegen** (siehe nächster Abschnitt).
3. **`start.bat` doppelklicken.**

Beim ersten Start legt `start.bat` automatisch eine virtuelle Umgebung (`.venv-local`) an und installiert alle Pakete aus `requirements.txt`. Das dauert einige Minuten. Danach startet die App und öffnet sich im Browser, normalerweise unter <http://localhost:8501>. Jeder weitere Start geht deutlich schneller.

### API-Key hinterlegen

**Variante A: `.env`-Datei (empfohlen).** Legen Sie im Projektordner (neben `pyproject.toml`) eine Datei `.env` mit folgendem Inhalt an:

```
ANTHROPIC_API_KEY=sk-ant-...
```

Die App sucht die `.env` zuerst im Projektordner, dann in den übergeordneten Ordnern. Änderungen greifen ohne Neustart.

**Variante B: Eingabe in der App.** Tragen Sie den Key in der Seitenleiste unter „API Zugang“ ein. Er gilt nur für die aktuelle Browser-Session. Die Eingabe hat Vorrang vor der `.env`.

Den Key prüfen Sie ohne Token-Kosten mit:

```
.venv-local\Scripts\python.exe scripts\check_api_key.py
```

> ⚠️ **Der API-Key ist ein Geheimnis.** Die `.env` steht in der `.gitignore` und darf nie committet, gepostet oder per Mail verschickt werden.

### Manueller Start (ohne `start.bat`)

```
python -m venv .venv-local
.venv-local\Scripts\pip install -r requirements.txt
set PYTHONPATH=src
.venv-local\Scripts\streamlit run src\goae\ui\app.py
```

Unter macOS/Linux heißt der Pfad `.venv-local/bin/…`, und `set PYTHONPATH=src` wird zu `export PYTHONPATH=src`.

Alternativ lässt sich das Paket mit `pip install -e .` installieren; dann ist `PYTHONPATH` nicht nötig. In PyCharm den Ordner `src` als „Sources Root“ markieren.

## Projektstruktur

| Datei / Ordner | Zweck |
|---|---|
| `src/goae/ui/app.py` | Streamlit-Oberfläche (Diff Checker, Richtlinien, AVB Update) |
| `src/goae/ui/diff_viewer.py`, `llm_log_view.py` | HTML-Diff-Darstellung und KI-Protokoll-Ansicht |
| `src/goae/avb/avb_updater.py` | AVB-Analyse mit Claude, Validierung, Word-Export, Änderungsprotokoll |
| `src/goae/avb/avb_requirements.py` | Einlesen, Prüfen und Gegenprüfen der Kundenvorgaben |
| `src/goae/avb/avb_coverage_check.py` | Deterministischer Recall- und Faktentreue-Check gegen die GoÄ-Datenbank |
| `src/goae/core/db.py` | SQLite-Schicht (Ziffern-Lookup, FTS5-Volltextsuche, Versionsvergleich) |
| `src/goae/core/parser.py` | Zerlegt GoÄ-Volltext in Ziffern-Chunks |
| `src/goae/core/llm_logger.py` | Protokoll aller KI-Aufrufe (Tokens, Kosten) in `logs/` |
| `src/goae/core/doc_convert.py` | Konvertierung alter `.doc`-Dateien |
| `src/goae/config.py` | Zentrale Pfade und `.env`-Laden |
| `src/goae/data/goae_versions.db` | GoÄ-Datenbank mit geltender GoÄ 2023 und Referentenentwurf 2026 (**wird zum Betrieb benötigt**) |
| `src/goae/data/goae_general_provisions_delta.json` | Gegenüberstellung der zentralen Bemessungsparagraphen alt/neu |
| `src/goae/data/mappings.json`, `golden_test_set.json` | Zuordnungen und Test-Set zur Qualitätsmessung |
| `scripts/start.bat`, `scripts/check_api_key.py` | Start der App; Prüfung von API-Keys ohne Token-Kosten |
| `Beispiel/` | Beispiel-AVB, Beispiel-Vorgaben und Beispiel-Ergebnisse |
| `.streamlit/config.toml` | Theme und Upload-Limit (50 GB) |

## Hinweise

- **Modell:** Wählbar in der Seitenleiste, Standard ist Claude Sonnet 4.6. Kosten und Tokens stehen im KI-Protokoll.
- **KI-Protokoll:** Jeder KI-Aufruf wird lokal in `logs/llm_calls.jsonl` gespeichert, auch die Prompts mit Dokumentinhalten. Der API-Key wird nie protokolliert. Die Ansicht erreichen Sie über `http://localhost:8501/?view=log`. Den Ordner `logs/` vor dem Weitergeben des Projekts löschen.
- **Datenschutz:** AVB-Texte und Richtlinien werden zur Analyse an die Anthropic-API übertragen. Prüfen Sie vor dem Einsatz mit echten Kundendaten die Vorgaben von Datenschutz und Compliance.
- **Fehlersuche:**
  - *„Python nicht gefunden“:* Python 3.10+ installieren und beim Setup „Add to PATH“ aktivieren.
  - *Paketinstallation scheitert:* Netzwerk, Proxy oder VPN prüfen. Dann den Ordner `.venv-local` löschen und `start.bat` erneut ausführen.
  - *KI-Funktionen antworten mit Fehler:* Key mit `check_api_key.py` prüfen.
