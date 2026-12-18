#!/usr/bin/env bash
# 一键复盘：自动定位 SpireAdvisor 的 Python，运行 review.py。
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
cd "$ROOT"

PY=""
if [ -n "${STS2_PYTHON:-}" ]; then
  PY="$STS2_PYTHON"
elif [ -x "$HOME/.spireadvisor/venv/bin/python" ]; then
  PY="$HOME/.spireadvisor/venv/bin/python"
else
  echo "错误：未找到 SpireAdvisor 的 Python 环境（~/.spireadvisor/venv）。 / ERROR: SpireAdvisor Python environment (~/.spireadvisor/venv) not found." >&2
  echo "请先安装 SpireAdvisor，并启动游戏一次，等它完成运行环境初始化后再试。 / Install SpireAdvisor, then launch the game once so it finishes setting up its runtime, then try again." >&2
  echo "下载地址：https://github.com/YuuLuo/spire-advisor / Download: https://github.com/YuuLuo/spire-advisor" >&2
  exit 1
fi

exec "$PY" "$ROOT/review.py" "$@"
