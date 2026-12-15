---
story: GO-94
title: Lint mit ruff einrichten
status: reviewed # draft | ready-for-review | reviewed (nur Intent Owner, Standard-Modus)
mode: standard
size: S
labels: []
reviewed_by: Franziska Hirzinger
reviewed_at: 15.12.2026
---

# GO-94 – Lint mit ruff einrichten

> Quelle: Vorgabe von Franziska Hirzinger im Chat (15.12.2026). Die Definition of Done verlangt
> "Lint grün", im Repo ist aber kein Linter eingerichtet (`lint_command = ""`). Jira nicht verbunden.

## Ziel
Das Team bekommt einen festen, reproduzierbaren Lint-Check, damit das Storyflow-Gate "Lint grün" prüfen kann.

## Akzeptanzkriterien
| AC-ID | Kriterium (testbar) | Quelle |
|---|---|---|
| AC-LINT-01 | `ruff` steht mit fester Version in `requirements.txt`, die Regelauswahl steht ausdrücklich in `pyproject.toml` (`[tool.ruff]`, `[tool.ruff.lint] select`), damit ein neues ruff-Release das Ergebnis nicht verändert. | Vorgabe Chat |
| AC-LINT-02 | `python -m ruff check .` im Projektordner endet mit Exit 0 (virtuelle Umgebungen ausgenommen). | Vorgabe Chat |
| AC-LINT-03 | Die volle Testsuite bleibt grün; keine Funktionsänderung durch die Bereinigung. | Ableitung (keine Regression) |

## Nicht-Ziele
- Kein Formatter (`ruff format`) und keine Umformatierung des ganzen Codes
- Keine Erweiterung auf die volle ruff-Standardauswahl (ruff 0.17: 86 Befunde) – eigene Story, falls gewünscht
- `storyflow.toml` (`lint_command`) ändert Claude nicht; das trägt der Mensch nach dem Merge ein
- Keine Änderung an Prompts, Pipeline-Logik oder UI-Verhalten

## Betroffene Dateien
- `requirements.txt`
- `pyproject.toml`
- `src/goae/core/llm_logger.py` (F401: ungenutzter Import)
- `src/goae/core/parser.py` (F401, E741)
- `src/goae/avb/avb_requirements.py` (E741)
- `src/goae/avb/avb_updater.py` (E741)
- `src/goae/ui/app.py` (E402 per Ausnahme in `pyproject.toml`, Code unverändert; F841 `reform_summary`, laut `service.py` toter Code)
- `tests/test_architecture.py`, `tests/test_service.py` (E741)
- `tests/test_lint.py` (neu)

## Datenschutz und Sicherheit
- [ ] Personenbezogene Daten
- [ ] Kundendokumente
- [ ] Authentifizierung oder Rechte
- [ ] Secrets oder Konfiguration
- [ ] LLM-Prompts, Modell oder Pipeline
- [ ] Infrastruktur oder Deployment

## Abhängigkeiten und offene Entscheidungen
- Entschieden (Intent Owner, Interview 15.12.2026): Regelauswahl `E4, E7, E9, F` (klassische ruff-Grundauswahl).
  Damit gibt es heute 28 Befunde: 16× E402 (alle in `ui/app.py`), 9× E741, 2× F401, 1× F841.
- Entschieden (Intent Owner, Interview 15.12.2026): E402 in `src/goae/ui/app.py` wird per `per-file-ignores`
  nur für diese Datei ausgenommen; die Importe bleiben, wo sie sind (Streamlit verlangt `st.set_page_config` zuerst).
- Entschieden (Intent Owner, Interview 15.12.2026): Standard-Modus bleibt (Router: `core/llm_logger.py`).
- Annahme: `ruff` kommt in `requirements.txt`, weil es keine eigene Dev-Datei gibt; es wird damit auch
  beim App-Start installiert (klein, keine Laufzeitwirkung).
- Annahme: AC-LINT-01 bis 03 stehen nur in der Spec, nicht im Szenarienkatalog.

## Offene Fragen an den Intent Owner
- keine (Interview beantwortet, siehe oben)
