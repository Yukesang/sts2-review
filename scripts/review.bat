@echo off
rem One-click review: find SpireAdvisor Python and run review.py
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
) else (
  echo [ERROR] SpireAdvisor Python environment not found.
  echo         Install SpireAdvisor, then launch the game once so it finishes setting up its runtime, then run this tool again.
  echo         Download: https://github.com/YuuLuo/spire-advisor
  "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0messages.ps1" missing_env 2>nul
  pause
  exit /b 1
)

"%PY%" "%ROOT%\review.py" %*
pause
