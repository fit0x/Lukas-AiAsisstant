@echo off
cd /d "%~dp0app"
if not exist "..\.venv\Scripts\python.exe" (
  echo Setting up Lukas for the first time...
  py -3.12 -m venv ..\.venv && ..\.venv\Scripts\python -m pip install -r ..\requirements.txt
)
rem Runs in the background: closing the window keeps Lukas next to the clock.
start "" "..\.venv\Scripts\pythonw.exe" supervisor.py
