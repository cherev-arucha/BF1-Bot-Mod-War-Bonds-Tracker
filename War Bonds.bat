@echo off
rem Opens the War Bonds window (no console window). Needs Python 3.9 or newer.
cd /d "%~dp0"
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if errorlevel 1 (
    echo War Bonds needs Python 3.9 or newer.
    echo Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH",
    echo then double-click this file again.
    pause
    exit /b 1
)
start "" pythonw -m warbonds.web %*
