#!/bin/bash
# 双击运行：一键复盘（扫描历史 → 增量推理 → 生成报告 → 打开看板）
cd "$(dirname "$0")"
bash scripts/review.sh
echo ""
echo "—— 完成，可关闭此窗口 / Done. You can close this window. ——"
