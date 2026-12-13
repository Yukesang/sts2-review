# sts2-review · 杀戮尖塔2 复盘系统

用 [SpireNet](https://github.com/YuuLuo/spirenet) AI 判断《杀戮尖塔2》里每一处**抓牌 / 事件**决策是否正确：自动读取本地游戏历史存档、本地推理，生成可交互复盘看板（**对局复盘 / 统计看板 / 卡牌偏好**）。

## 特性

- **傻瓜式**：双击 `review.command`（macOS）/ `review.bat`（Windows），自动完成「扫描历史 → 增量推理 → 生成报告 → 打开看板」。
- **自包含看板**：生成的 `data/report.html` 内嵌全部数据，双击即开，也可单独发给别人（无需数据文件、无需拖拽）。
- **增量**：只处理新对局，之后每次几秒内更新。
- 指标只用 **policy / delta_logit**（历史重建的 pwin 不可靠，仅作参考展示）。

## 安装（一次）

1. 安装《杀戮尖塔2》和 [SpireAdvisor](https://github.com/YuuLuo/spire-advisor)（它会自动搭好 Python + torch + 模型目录）。
2. 从 [YuuLuo/spirenet/releases](https://github.com/YuuLuo/spirenet/releases) 下载至少一个角色权重 `.pt`，放入 SpireAdvisor 的模型目录：
   - macOS：`~/Library/Application Support/SpireAdvisor/models/`
   - Windows：`%LOCALAPPDATA%\SpireAdvisor\models\`
3. 双击 `install.command`（macOS）/ `install.bat`（Windows）检查依赖是否就绪。

## 使用（每次）

- macOS：双击 `review.command`
- Windows：双击 `scripts\review.bat`

或命令行：

```bash
bash scripts/review.sh             # 增量：只处理新对局
bash scripts/review.sh --force     # 忽略增量，全量重跑
bash scripts/review.sh --limit 2   # 只跑最新 2 局（测试）
bash scripts/review.sh --skip-infer  # 跳过推理，只重做后处理 + 报告
```

## 目录结构

```
reviewer/     Python 流水线（.run → 决策点 → 推理 → 中文标签 → meta → 报告）
viewer/       单文件看板（3 个 tab）
scripts/      一键脚本 + 依赖检查（macOS / Windows）
vocab/        词表 / 本地化（pinned v0.115.0）
third_party/  vendored SpireAdvisor server 代码（MIT）
data/         生成产物（gitignore）：runs.jsonl + reviews/ + meta.json + report.html
```

## 环境变量（可选覆盖）

`STS2_SAVES_DIR`（存档根目录）/ `STS2_VOCAB_DIR` / `STS2_MODELS_DIR` / `STS2_PYTHON` / `STS2_DATA_DIR` / `STS2_PORT`

## 许可证

本项目代码：MIT。

- 推理服务代码（`third_party/spire-advisor/`）：MIT © 2026 YuuLuo，来自 [YuuLuo/spire-advisor](https://github.com/YuuLuo/spire-advisor)。
- SpireNet 模型权重：见 [YuuLuo/spirenet](https://github.com/YuuLuo/spirenet)，运行时从 Releases 下载，**不入库**。
- 中文卡名 / 事件译名（`vocab/fair-localization-zhs.json`）：版权归 Mega Crit Games，仅供学习研究使用。

详见 [docs/PLAN.md](docs/PLAN.md)。
