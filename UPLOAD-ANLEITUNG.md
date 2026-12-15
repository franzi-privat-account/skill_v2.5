# Projekt-Pack v0.2.6 – was wohin gehört

Alles aus diesem Ordner **in das Hauptverzeichnis** des Sandbox-Repos hochladen
(neben `pyproject.toml`), nicht den Ordner `goae-project-pack` selbst.

## Jetzt hochladen
- `CLAUDE.md`, `storyflow.toml`, `.mcp.json`
- `.claude/` (settings.json, Patterns-Skill, Beispiel für Stufe 4)
- `specs/GO-PILOT/spec.md` (Beispiel)
- `docs/acceptance-scenarios.md` (Testkatalog)

## Noch NICHT hochladen
- `.github/workflows/storyflow-gates.yml` erst in Stufe 4. Vorher zeigt sie auf ein
  Marketplace-Repo, das es noch nicht gibt, und jeder Pull Request bekäme einen roten Check.
  Dann `<TEAM-ORG>` ersetzen und das Secret `STORYFLOW_READ_TOKEN` anlegen.

## Zusätzlich aus dem GoÄ-Ordner nachladen, falls auf GitHub noch nicht sichtbar
`.gitignore` (schützt die `.env`!) und `.streamlit/config.toml`.

## Vor dem lokalen Test
Virtuelle Umgebung anlegen und aktivieren, dann Claude Code daraus starten, sonst scheitern
die Tests am fehlenden Paket `anthropic`:
```
python -m venv .venv-local
.venv-local\Scripts\activate
pip install -r requirements.txt
python -m pytest -q            # erwartet (Stand 15.12.2026): 302 passed, 1 xfailed
claude --plugin-dir <Pfad>\storyflow-marketplace\plugins\storyflow
```

Windows: im Explorer **Ansicht → Einblenden → Ausgeblendete Elemente** einschalten.
