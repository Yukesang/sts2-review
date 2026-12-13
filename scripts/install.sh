#!/usr/bin/env bash
# 首次安装：确认 SpireAdvisor venv 就绪，并自动下载模型权重。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"

echo "== sts2-review 依赖检查 =="

# 1) venv
PY="$HOME/.spireadvisor/venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "  [缺失] 未找到 SpireAdvisor venv。"
  echo "         请先安装 SpireAdvisor（会自动搭好 python + torch）："
  echo "         https://github.com/YuuLuo/spire-advisor"
  exit 1
fi
echo "  [OK] SpireAdvisor venv: $HOME/.spireadvisor/venv"

# 2) 模型权重（缺失则自动从 releases 下载）
echo "  [..] 检查 / 下载模型权重..."
cd "$ROOT"
if ! "$PY" -m reviewer.weights; then
  echo "  [缺失] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases 下载 .pt 放入模型目录。"
  exit 1
fi

echo ""
echo "依赖就绪。以后每次双击 review.command 即可更新复盘（新角色权重也会自动补齐）。"
