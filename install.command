#!/bin/bash
# 双击运行：首次依赖检查（SpireAdvisor venv + 模型权重）
cd "$(dirname "$0")"
bash scripts/install.sh
echo ""
read -n 1 -s -r -p "按任意键关闭... / Press any key to close..."
echo ""
