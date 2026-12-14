# Lauf GO-4

## Modus
- Risk-Router: express (keine Gründe)
- Mensch hat beim Aufruf mit `--standard` hochgestuft (Umbau des Pipeline-Kerns, Analyse gegen den Code gewünscht)

## Hinweise
- Jira nicht verbunden: Ticket-Text kam beim Aufruf, Assignee nicht geprüft
- Frei-Check: kein Branch `feature/GO-4-*`, kein offener PR (REST-Fallback, GraphQL in Cloud-Sitzung gesperrt)

## Tasks
| Task | Testname | Rot gesehen | Grün gesehen | Commit |
|---|---|---|---|---|

## Build-Freigabe
- 14.12.2026, Franziska Hirzinger (Intent Owner) im Chat: "Build released"
- Größe: Plan mit 10 Tasks / ca. 12,25 h ohne Schnitt freigegeben (über M laut DoR; A18 bleibt als Hinweis im PR)
- Toter Code beim Analysestart bleibt (Standard des Plans, keine abweichende Entscheidung)

## Start
- Branch: `feature/GO-4-avb-pipeline-service-schicht` (von `main` nach Merge von PR #1)
- GitHub-Issue: #2 · Draft-PR: #3 (beide über REST, GraphQL in Cloud-Sitzung gesperrt)
- Jira (Probebetrieb, nichts geschrieben): würde GO-4 auf "In Progress" setzen, Franziska Hirzinger zuweisen und kommentieren: "Storyflow: Branch feature/GO-4-avb-pipeline-service-schicht, Draft-PR #3, Issue #2"
