@echo off
rem First-time setup: check SpireAdvisor Python and auto-download model weights
setlocal
set "HERE=%~dp0"
set "ROOT=%HERE%.."
if not exist "%ROOT%\review.py" (
  if exist "%HERE%review.py" (
    set "ROOT=%HERE%"
  ) else (
    echo   [ERROR] review.py not found.
    echo           Extract the complete release zip and run scripts\install.bat from inside it.
    pause
    exit /b 1
  )
)
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"
if not exist "%ROOT%\reviewer\weights.py" (
  echo   [ERROR] reviewer folder not found: "%ROOT%\reviewer"
  echo           Please extract the complete release zip and try again.
  pause
  exit /b 1
)
rem SpireAdvisor portable Python is embeddable and may ignore PYTHONPATH.
rem The inline launcher below inserts the project root into sys.path itself.
set "REVIEWER_ROOT=%ROOT%"
set "PYTHONUTF8=1"

set "PY="
if defined STS2_PYTHON (
  set "PY=%STS2_PYTHON%"
) else if exist "%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe" (
  set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
) else if exist "%USERPROFILE%\.spireadvisor\py311\python.exe" (
  set "PY=%USERPROFILE%\.spireadvisor\py311\python.exe"
)
if not defined PY set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo   [MISSING] SpireAdvisor Python environment not found.
  echo             Install SpireAdvisor, then launch the game once so it finishes setting up its runtime.
  echo             Download: https://github.com/YuuLuo/spire-advisor
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" missing_env 2>nul
  pause
  exit /b 1
)
echo   [OK] Python: %PY%
echo   [..] Project: %ROOT%
echo   [..] Checking / downloading model weights...
"%PY%" -c "import os,sys,runpy; sys.path.insert(0, os.environ['REVIEWER_ROOT']); runpy.run_module('reviewer.weights', run_name='__main__')"
if errorlevel 1 (
  echo   [MISSING] Weight download failed.
  echo             Download .pt files from https://github.com/YuuLuo/spirenet/releases
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" weight_failed 2>nul
  pause
  exit /b 1
)

echo.
echo Ready. Double-click review.bat (or scripts\review.bat) to run the review.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" ready 2>nul
pause
