@echo off
cd /d "%~dp0.."

if not exist ".venv-local\Scripts\streamlit.exe" (
    echo [1/2] Erstelle virtuelle Umgebung und installiere Pakete...

    :: Windows Python Launcher (py.exe), Fallback: python im PATH
    py -m venv .venv-local >nul 2>&1
    if not exist ".venv-local\Scripts\python.exe" (
        python -m venv .venv-local >nul 2>&1
    )

    if not exist ".venv-local\Scripts\python.exe" (
        echo.
        echo FEHLER: Python nicht gefunden.
        echo Bitte Python 3.10+ von https://python.org installieren
        echo oder den IT-Support kontaktieren.
        pause
        exit /b 1
    )

    .venv-local\Scripts\pip install -r requirements.txt --quiet
    echo Fertig.
)

echo [2/2] Starte GoAe Intelligence Layer...
set "PYTHONPATH=%CD%\src"
.venv-local\Scripts\streamlit run src\goae\ui\app.py
pause
