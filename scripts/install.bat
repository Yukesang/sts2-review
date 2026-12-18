@echo off
rem First-time setup: check SpireAdvisor Python and auto-download model weights
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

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

echo   [..] Checking / downloading model weights...
"%PY%" -m reviewer.weights
if errorlevel 1 (
  echo   [MISSING] Weight download failed.
  echo             Download .pt files from https://github.com/YuuLuo/spirenet/releases
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" weight_failed 2>nul
  pause
  exit /b 1
)

echo.
echo Ready. Double-click scripts\review.bat to run the review.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" ready 2>nul
pause
