#!/usr/bin/env bash
# 首次安装检查：确认 SpireAdvisor 的 venv 与模型权重就绪。
set -euo pipefail

echo "== sts2-review 依赖检查 =="

# 1) venv
if [ -x "$HOME/.spireadvisor/venv/bin/python" ]; then
  echo "  [OK] SpireAdvisor venv: $HOME/.spireadvisor/venv"
else
  echo "  [缺失] 未找到 SpireAdvisor venv。"
  echo "         请先安装 SpireAdvisor（它会自动搭好 python + torch）："
  echo "         https://github.com/YuuLuo/spire-advisor"
  exit 1
fi

# 2) 模型权重
MODELS="${STS2_MODELS_DIR:-$HOME/Library/Application Support/SpireAdvisor/models}"
if [ -d "$MODELS" ] && ls "$MODELS"/*.pt >/dev/null 2>&1; then
  n=$(ls "$MODELS"/*.pt | wc -l | tr -d ' ')
  echo "  [OK] 模型权重: $n 个 .pt（$MODELS）"
else
  echo "  [缺失] 未找到模型权重 .pt（$MODELS）。"
  echo "         请从 https://github.com/YuuLuo/spirenet/releases 下载对应角色权重放入该目录。"
  exit 1
fi

echo ""
echo "依赖就绪。以后每次双击 scripts/review.sh（或运行 review.command）即可更新复盘。"
