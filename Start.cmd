@echo off
setlocal
cd /d "%~dp0"
set ORT_DISABLE_TELEMETRY=1
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe (
  echo Run setup_windows.cmd first.
  pause
  exit /b 1
)
if not exist cardocr-core.exe (
  echo Build cardocr-core.exe first; see README_KO.md.
  pause
  exit /b 1
)
.venv\Scripts\python.exe src\drop_app.py
if errorlevel 1 pause
