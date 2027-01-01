@echo off
setlocal
set ORT_DISABLE_TELEMETRY=1
set PYTHONUTF8=1
set PIP_NO_INDEX=1
set PIP_DISABLE_PIP_VERSION_CHECK=1
set APP=C:\CardOCRLocal
set SRC=C:\CardOCRInput
set OUT=C:\CardOCROutput
if exist "%APP%" goto :fail
mkdir "%APP%" || goto :fail
xcopy "%SRC%\*" "%APP%\" /E /I /H /Y >nul || goto :fail
powershell.exe -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; $h=(Get-Content -LiteralPath 'C:\CardOCRLocal\python_installer.sha256').Trim(); $s=Get-AuthenticodeSignature -LiteralPath 'C:\CardOCRLocal\python_installer.exe'; if ((Get-FileHash 'C:\CardOCRLocal\python_installer.exe' -Algorithm SHA256).Hash -ne $h -or $s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Python Software Foundation') { exit 1 }" || goto :fail
start /wait "" "%APP%\python_installer.exe" /quiet InstallAllUsers=0 TargetDir=C:\CardOCRLocal\Python Include_launcher=0 Include_tcltk=1 Include_pip=1 Include_test=0 PrependPath=0 || goto :fail
if not exist "%APP%\Python\python.exe" goto :fail
"%APP%\Python\python.exe" -m venv "%APP%\.venv" || goto :fail
"%APP%\.venv\Scripts\python.exe" -m pip install --no-index --find-links="%APP%\wheels" --only-binary=:all: --require-hashes -r "%APP%\src\requirements-win312.lock" || goto :fail
"%APP%\.venv\Scripts\python.exe" -c "import sys;sys.path.insert(0,r'%APP%\src');from model_setup import checked_paths;checked_paths()" || goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\sandbox_native_probe.py" > "%OUT%\native_probe.json" || goto :fail
echo Native outbound probe complete. Running synthetic CLI acceptance checks.
if exist "%OUT%\synthetic_ok.xlsx" goto :fail
if exist "%OUT%\synthetic_bad.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\src\convert.py" "%APP%\src\synthetic\synthetic_explicit_month_ok.pdf" "%OUT%\synthetic_ok.xlsx" > "%OUT%\synthetic_ok_result.json"
if not "%ERRORLEVEL%"=="0" goto :fail
if not exist "%OUT%\synthetic_ok.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\src\convert.py" "%APP%\src\synthetic\synthetic_explicit_month_bad_total.pdf" "%OUT%\synthetic_bad.xlsx" > "%OUT%\synthetic_bad_result.json"
if not "%ERRORLEVEL%"=="2" goto :fail
if exist "%OUT%\synthetic_bad.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\src\convert.py" "%APP%\src\synthetic\synthetic_explicit_month_bad_total.pdf" "%OUT%\synthetic_bad_review.xlsx" --review > "%OUT%\synthetic_bad_review_result.json"
if not "%ERRORLEVEL%"=="2" goto :fail
if exist "%OUT%\synthetic_bad_review.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" -c "import json,pathlib;d=json.load(open(r'%OUT%\synthetic_bad_review_result.json',encoding='utf-8'));assert d.get('review_saved') and d.get('review_totals_partial') and pathlib.Path(d['output']).is_file()" || goto :fail
if exist "%OUT%\synthetic_fee_policy.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\src\convert.py" "%APP%\src\synthetic\synthetic_explicit_month_fee_policy.pdf" "%OUT%\synthetic_fee_policy.xlsx" > "%OUT%\synthetic_fee_policy_result.json"
if not "%ERRORLEVEL%"=="0" goto :fail
if not exist "%OUT%\synthetic_fee_policy.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" -c "import json; d=json.load(open(r'%OUT%\synthetic_fee_policy_result.json',encoding='utf-8')); assert d.get('policy_date_rows')==2 and d.get('rows')==4 and d.get('passed_checks')==d.get('checks')" || goto :fail
if exist "%OUT%\synthetic_missing_billing_month.xlsx" goto :fail
"%APP%\.venv\Scripts\python.exe" "%APP%\src\convert.py" "%APP%\src\synthetic\synthetic_ok.pdf" "%OUT%\synthetic_missing_billing_month.xlsx" > "%OUT%\synthetic_missing_billing_month_result.json"
if not "%ERRORLEVEL%"=="2" goto :fail
if exist "%OUT%\synthetic_missing_billing_month.xlsx" goto :fail
echo Synthetic CLI normal output, mismatch blocking, review workbook and undated-fee policy passed. Starting GUI. No real PDFs allowed.
"%APP%\.venv\Scripts\python.exe" "%APP%\src\drop_app.py" --output-dir "%OUT%" --strict-trial
exit /b %errorlevel%
:fail
echo Setup or synthetic acceptance failed. No real document conversion is permitted.
pause
exit /b 1
