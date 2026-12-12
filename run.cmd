@echo off
rem YuuTranslate launcher (ASCII only + CRLF: cmd.exe needs both)
setlocal
cd /d "%~dp0"

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

"%PY%" main.py %*
if errorlevel 1 (
  echo.
  echo Failed to start.
  echo If dependencies are missing, run:  python tools\bootstrap_deps.py
  echo If the offline dictionary is missing, run:  python tools\fetch_ecdict.py
  if "%~1"=="" pause
)
endlocal
