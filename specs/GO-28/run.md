# GO-28 – Laufprotokoll

- Vorgangstyp vom Menschen bestätigt: Story (Child Work Item von Epic GO-4).
- Umfang eingegrenzt (Franziska Hirzinger, 15.12.2026): nur vorhandene Pipeline; "library blocks" entfallen.
- Modus: standard (Router: Secrets oder Konfiguration angekreuzt; src/goae/config.py).
- Interview (15.12.2026): Speichern von Kundendokumenten laut Hub erlaubt; SQLAlchemy; Speicherordner per Einstellung (lokal var/, Container /data); nur Service.
- Hub-Abgleich (15.12.2026): Im Test-Hub sind #6 (Aufbewahrung/Löschung) und #9 (Upload ohne Inhaltsprüfung) noch offen. Laut Franziska Hirzinger im echten Projekt entschieden; Eintrag im Hub fehlt nur in der Testumgebung. Daher nicht blockiert.
- Plan: Planer; unabhängiges Plan-Review (0 blocker, 2 major, 11 minor) eingearbeitet.
- Analyse: 0 kritisch, 1 hoch (A1, im Plan aufgelöst), 11 niedrig (eingearbeitet bzw. als Risiko/Folge-Story geführt).
- Build-Gate (15.12.2026): freigegeben von Franziska Hirzinger.
- Start: Branch feature/GO-28-speicher-grundlage-dokumente-analysen, Issue #13, Draft-PR #14 (REST). Jira (Probebetrieb): würde GO-28 auf In Progress setzen, zuweisen und mit Branch und PR-Link kommentieren.

## Build (Standard, ein Builder pro Task)

Vor Task 1: `SQLAlchemy==2.1.10` in `.venv-local` installiert (Import ok). Baseline 305 passed, 1 xfailed.

| Task | Testname | rot gesehen | grün gesehen | Commit |
|---|---|---|---|---|
| 1 | test_ac_ops_02_database_url_from_env | ja (AttributeError, `database_url` fehlt) | ja | 0a1d44c |
| 1 | test_ac_ops_02_default_url_is_sqlite_file_in_storage_dir | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_02_postgres_url_passed_through_unchanged | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_02_sqlalchemy_pinned_in_requirements | ja (Zeile fehlte) | ja | 0a1d44c |
| 1 | test_ac_ops_03_storage_dir_from_env | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_03_default_storage_dir_is_root_var | ja (AttributeError) | ja | 0a1d44c |
| 1 | test_ac_ops_03_var_is_gitignored | ja (`var/` fehlte) | ja | 0a1d44c |

Task 1: Suite 312 passed, 1 xfailed (305 + 7 neue). Keine Abweichungen vom Plan.
