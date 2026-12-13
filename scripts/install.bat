@echo off
rem 首次安装：确认 SpireAdvisor venv 并自动下载模型权重
setlocal
set "ROOT=%~dp0.."
cd /d "%ROOT%"

set "PY=%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo   [缺失] 未找到 SpireAdvisor venv。
  echo          请先安装 SpireAdvisor：https://github.com/YuuLuo/spire-advisor
  pause
  exit /b 1
)
echo   [OK] SpireAdvisor venv

echo   [..] 检查/下载模型权重...
"%PY%" -m reviewer.weights
if errorlevel 1 (
  echo   [缺失] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases 下载。
  pause
  exit /b 1
)

echo.
echo 依赖就绪。以后双击 review.bat 即可更新复盘（新角色权重也会自动补齐）。
pause
