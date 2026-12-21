@echo off
rem One-click review: find SpireAdvisor Python and run review.py
setlocal
set "HERE=%~dp0"
set "ROOT=%HERE%.."
if not exist "%ROOT%\review.py" (
  if exist "%HERE%review.py" (
    set "ROOT=%HERE%"
  ) else (
    echo   [ERROR] review.py not found.
    echo           Extract the complete release zip and run scripts\review.bat from inside it.
    pause
    exit /b 1
  )
)
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
cd /d "%ROOT%"
if not exist "%ROOT%\reviewer\pipeline.py" (
  echo   [ERROR] reviewer folder not found: "%ROOT%\reviewer"
  echo           Please extract the complete release zip and try again.
  pause
  exit /b 1
)
rem SpireAdvisor portable Python is embeddable and may ignore PYTHONPATH;
rem review.py inserts its own folder into sys.path.
set "PYTHONUTF8=1"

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
