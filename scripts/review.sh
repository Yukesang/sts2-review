#!/usr/bin/env bash
# 一键复盘：自动定位 SpireAdvisor 的 venv python，运行 review.py。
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
  echo "错误：未找到 SpireAdvisor 的 python（~/.spireadvisor/venv）。" >&2
  echo "请先安装 SpireAdvisor：https://github.com/YuuLuo/spire-advisor" >&2
  exit 1
fi

exec "$PY" "$ROOT/review.py" "$@"
