@echo off
setlocal
cd /d "%~dp0"
echo Initial setup only. Do not select or open a card statement.
where py >nul 2>nul || (echo Install official Python 3.12 x64 first. & pause & exit /b 1)
py -3.12 -m venv .venv || goto :fail
if exist wheels\ (
  .venv\Scripts\python.exe -m pip install --no-index --find-links=wheels --only-binary=:all: --require-hashes -r src\requirements-win312.lock || goto :fail
) else (
  .venv\Scripts\python.exe -m pip install --only-binary=:all: --require-hashes -r src\requirements-win312.lock || goto :fail
)
.venv\Scripts\python.exe src\model_setup.py || goto :fail
if not exist cardocr-core.exe (
  echo No bundled Rust executable. Run build_core_windows.cmd.
  pause
  exit /b 1
)
echo Setup complete. Disconnect network before running Start.cmd.
pause
exit /b 0
:fail
echo Setup failed. See README_KO.md. No original PDF is opened.
pause
exit /b 1
