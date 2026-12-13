@echo off
rem 一键复盘（Windows）：定位 SpireAdvisor venv 的 python 运行 review.py
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

set "PY="
if defined STS2_PYTHON (
  set "PY=%STS2_PYTHON%"
) else if exist "%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe" (
  set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
) else (
  echo 错误：未找到 SpireAdvisor 的 python（%%USERPROFILE%%\.spireadvisor\venv）。
  echo 请先安装 SpireAdvisor：https://github.com/YuuLuo/spire-advisor
  pause
  exit /b 1
)

"%PY%" "%ROOT%\review.py" %*
pause
