@echo off
rem Build the exe. Prereq: python tools\bootstrap_deps.py --with-build
setlocal
cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

"%PY%" -m PyInstaller --noconfirm --clean YuuTranslate.spec
if errorlevel 1 (
  echo.
  echo Build failed.
  if "%~1"=="" pause
  exit /b 1
)

echo.
echo Done: dist\YuuTranslate.exe
if "%~1"=="" pause
