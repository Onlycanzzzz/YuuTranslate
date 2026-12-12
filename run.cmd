@echo off
rem YuuTranslate 启动脚本
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe

"%PY%" main.py %*
if errorlevel 1 (
  echo.
  echo 启动失败。如果提示缺少依赖，先运行: python tools\bootstrap_deps.py
  pause
)
