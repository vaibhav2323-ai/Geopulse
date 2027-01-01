@echo off
rem Starts this trial copy of GeoPulse 1.5 with its own data, only on this computer. Close the window to stop it.
cd /d "%~dp0"
set "TERRAMIND_DATA_DIR=%~dp0trial_data"
set "TERRAMIND_DB_PATH=%~dp0trial_data\events.sqlite"
set GEOPULSE_AUTH=off
set PYTHONUTF8=1
if not exist trial_data mkdir trial_data
echo GeoPulse 1.5: open http://127.0.0.1:8015 in the browser.
".venv\Scripts\python.exe" -m uvicorn terramind_api.main:app --host 127.0.0.1 --port 8015
pause
