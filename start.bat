@echo off
rem Double-click to start the app. The first run may install the libraries and need internet.
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
if not exist "%PY%" (
    py -m venv .venv || python -m venv .venv
)
if not exist "%PY%" (
    echo Python was not found. Install Python 3.10 or newer from python.org, then try again.
    pause
    exit /b 1
)
echo Checking the libraries...
"%PY%" -m pip install -q -r requirements.txt || echo Could not check the libraries. Trying to start anyway.
echo Open http://127.0.0.1:8000 in your browser. Press Ctrl+C here to stop.
"%PY%" -m uvicorn app.main:app
pause
