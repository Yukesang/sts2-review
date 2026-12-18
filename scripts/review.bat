@echo off
rem One-click review: find SpireAdvisor venv python and run review.py
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

set "PY="
if defined STS2_PYTHON (
  set "PY=%STS2_PYTHON%"
) else if exist "%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe" (
  set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
) else (
  echo [ERROR] SpireAdvisor python not found: %USERPROFILE%\.spireadvisor\venv
  echo         Install SpireAdvisor first: https://github.com/YuuLuo/spire-advisor
  pause
  exit /b 1
)

"%PY%" "%ROOT%\review.py" %*
pause
