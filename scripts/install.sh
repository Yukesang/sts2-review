#!/usr/bin/env bash
# 首次安装：确认 SpireAdvisor venv 就绪，并自动下载模型权重。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"

say() { printf '%s / %s\n' "$1" "$2"; }

say "== sts2-review 依赖检查 ==" "== sts2-review dependency check =="

# 1) Python 环境（STS2_PYTHON 优先，其次 SpireAdvisor venv）
PY=""
if [ -n "${STS2_PYTHON:-}" ]; then
  PY="$STS2_PYTHON"
elif [ -x "$HOME/.spireadvisor/venv/bin/python" ]; then
  PY="$HOME/.spireadvisor/venv/bin/python"
fi
if [ -z "$PY" ]; then
  say "  [缺失] 未找到 SpireAdvisor 的 Python 环境（venv）。" "  [MISSING] SpireAdvisor Python environment (venv) not found."
  say "         请先安装 SpireAdvisor，并启动游戏一次，等它完成运行环境初始化后再试。" "         Install SpireAdvisor, then launch the game once so it finishes setting up its runtime, then try again."
  say "         下载地址：https://github.com/YuuLuo/spire-advisor" "         Download: https://github.com/YuuLuo/spire-advisor"
  exit 1
fi
echo "  [OK] Python: $PY"

# 2) 模型权重（缺失则自动从 releases 下载）
say "  [..] 检查并下载模型权重..." "  [..] Checking and downloading model weights..."
cd "$ROOT"
if ! "$PY" -m reviewer.weights; then
  say "  [缺失] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases 下载 .pt 放入模型目录。" "  [MISSING] Weight download failed. Download .pt files from https://github.com/YuuLuo/spirenet/releases into the models folder."
  exit 1
fi

echo ""
say "依赖就绪。以后每次双击 review.command 即可更新复盘（新角色权重也会自动补齐）。" "Dependencies ready. Double-click review.command each time to update your review (new character weights are also filled in automatically)."
