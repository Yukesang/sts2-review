@echo off
rem 首次安装检查（Windows）
setlocal

echo == sts2-review 依赖检查 ==

if exist "%USERPROFILE%\.spireadvisor\venv\Scripts\python.exe" (
  echo   [OK] SpireAdvisor venv: %%USERPROFILE%%\.spireadvisor\venv
) else (
  echo   [缺失] 未找到 SpireAdvisor venv。
  echo          请先安装 SpireAdvisor：https://github.com/YuuLuo/spire-advisor
  pause
  exit /b 1
)

set "MODELS=%LOCALAPPDATA%\SpireAdvisor\models"
if defined STS2_MODELS_DIR set "MODELS=%STS2_MODELS_DIR%"
if exist "%MODELS%\*.pt" (
  echo   [OK] 模型权重目录: %MODELS%
) else (
  echo   [缺失] 未找到模型权重 .pt（%MODELS%）。
  echo          请从 https://github.com/YuuLuo/spirenet/releases 下载对应角色权重放入该目录。
  pause
  exit /b 1
)

echo.
echo 依赖就绪。以后每次双击 scripts\review.bat 即可更新复盘。
pause
