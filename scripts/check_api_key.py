"""Prüft Anthropic API-Keys ohne Token-Kosten (fragt nur die Modell-Liste ab). Keys werden nie vollständig angezeigt.

Aufruf:  .venv-local\\Scripts\\python.exe check_api_key.py
Prüft ANTHROPIC_API_KEY aus der Umgebung und aus allen .env-Dateien in diesem und den übergeordneten Ordnern;
danach können weitere Keys verdeckt eingegeben werden (Eingabe erscheint nicht im Terminal).
Mit --nur-env werden nur die gefundenen Keys geprüft, ohne Eingabeaufforderung.
"""
import getpass
import os
import sys
from pathlib import Path

import anthropic
from dotenv import dotenv_values


def _masked(key: str) -> str:
    return f"{key[:10]}…{key[-4:]}" if len(key) > 20 else "(zu kurz / kein gültiges Format)"


def check(label: str, key: str) -> None:
    key = key.strip().strip('"').strip("'")
    prefix = f"{label} [{_masked(key)}]"
    try:
        models = anthropic.Anthropic(api_key=key, max_retries=0, timeout=20).models.list(limit=3)
        print(f"  ✅ {prefix}: GÜLTIG (z.B. {', '.join(m.id for m in models.data)})")
    except anthropic.AuthenticationError:
        print(f"  ❌ {prefix}: UNGÜLTIG oder widerrufen (401)")
    except anthropic.PermissionDeniedError:
        print(f"  ⚠️ {prefix}: Key gültig, aber ohne Berechtigung (403)")
    except anthropic.APIConnectionError:
        print(f"  🌐 {prefix}: keine Verbindung zur API (Netz/Proxy/VPN prüfen)")
    except anthropic.APIStatusError as e:
        print(f"  ⚠️ {prefix}: HTTP {e.status_code}")


def main() -> None:
    found: dict[str, str] = {}
    if os.environ.get("ANTHROPIC_API_KEY"):
        found.setdefault(os.environ["ANTHROPIC_API_KEY"].strip(), "Umgebungsvariable")
    for folder in [Path(__file__).resolve().parent, *Path(__file__).resolve().parents]:
        env_file = folder / ".env"
        if env_file.is_file():
            key = (dotenv_values(env_file).get("ANTHROPIC_API_KEY") or "").strip()
            if key:
                found.setdefault(key, str(env_file))

    print("Gefundene Keys:" if found else "Keine Keys in Umgebung oder .env-Dateien gefunden.")
    for key, source in found.items():
        check(source, key)

    if "--nur-env" not in sys.argv and sys.stdin.isatty():
        while True:
            key = getpass.getpass("\nWeiteren Key prüfen (Eingabe verdeckt, Enter = beenden): ")
            if not key.strip():
                break
            check("Eingegebener Key", key)


if __name__ == "__main__":
    main()
