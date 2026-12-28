@echo off
rem Sets Lukas up on this PC. Run it again any time: it only installs what is missing.
rem "Install Lukas.cmd" check   looks at the setup without installing anything.
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
set "CHECK="
if /i "%~1"=="check" set "CHECK=1"

py -3.12 -c "print()" >nul 2>&1
if errorlevel 1 (
  echo Python 3.12 is not installed.
  echo Get it from https://www.python.org/downloads/release/python-31210/ then run this again.
  goto :failed
)
echo [ok] Python 3.12

if not exist "%PY%" (
  if defined CHECK (
    echo [missing] Lukas's own Python environment. Run this file without "check".
    goto :failed
  )
  echo Creating Lukas's Python environment...
  py -3.12 -m venv .venv || goto :failed
)
echo [ok] Python environment
if not defined CHECK git config core.hooksPath .githooks >nul 2>&1

if not defined CHECK (
  echo Installing what Lukas needs. The first time takes several minutes...
  "%PY%" -m pip install --upgrade pip >nul
  "%PY%" -m pip install -r requirements.txt || goto :failed
)
"%PY%" -c "import PyQt6, google.genai, numpy, keyring, cryptography, psutil, mss, PIL, chess" || (
  echo [missing] Some parts are not installed. Run this file without "check".
  goto :failed
)
echo [ok] Required parts
if not defined CHECK "%PY%" -c "from faster_whisper import download_model; download_model('tiny.en')" && echo [ok] Offline speech model

"%PY%" -c "import mediapipe" >nul 2>&1 && ( echo [ok] Hand gestures ) || echo [optional] Hand gestures are not installed. See the end of requirements.txt.

set "OLLAMA=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
where ollama >nul 2>&1 && set "OLLAMA=ollama"
"%OLLAMA%" --version >nul 2>&1 && ( echo [ok] Ollama ) || echo [optional] Ollama is not installed, so there is no local AI. Get it from https://ollama.com/download

echo.
echo Done. Start Lukas with "Start Lukas.cmd".
if not defined CHECK pause
exit /b 0

:failed
echo.
echo Setup did not finish.
if not defined CHECK pause
exit /b 1
