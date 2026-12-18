@echo off
rem First-time setup: check SpireAdvisor venv and auto-download model weights
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo   [MISSING] SpireAdvisor venv not found.
  echo             Install SpireAdvisor first: https://github.com/YuuLuo/spire-advisor
  pause
  exit /b 1
)
echo   [OK] SpireAdvisor venv

echo   [..] Checking / downloading model weights...
"%PY%" -m reviewer.weights
if errorlevel 1 (
  echo   [MISSING] Weight download failed.
  echo             Download .pt files from https://github.com/YuuLuo/spirenet/releases
  pause
  exit /b 1
)

echo.
echo Ready. Double-click scripts\review.bat to run the review.
pause
