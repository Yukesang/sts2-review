# sts2-review · 杀戮尖塔2 复盘系统

> **版本 v0.4.8** · [Releases](https://github.com/Yukesang/sts2-review/releases) · [English](./README.md)

用 [SpireNet](https://github.com/YuuLuo/spirenet) AI 判断《杀戮尖塔2》里每一处**抓牌 / 事件 / 选遗物 / 选药水 / 休息 / 商店**决策是否正确：自动读取本地游戏历史存档、本地推理，生成可交互复盘看板（**对局复盘 / 统计看板 / 卡牌偏好**）。

## 截图

**对局复盘**：单局卡片按 S / A / B / C / D 分级，点进去逐手看「你选了什么 vs AI 首选」。

![对局复盘](docs/screenshots/review.png)

**统计看板**：全部历史对局的评分曲线与分布。

![统计看板](docs/screenshots/stats.png)

**卡牌偏好**：AI 抓取概率 vs 你的实际抓取率，找出「AI 想要但你不抓」的牌。

![卡牌偏好](docs/screenshots/cards.png)

## 特性

- **傻瓜式**：双击 `review.command`（macOS）/ `review.bat`（Windows），自动完成「扫描历史 → 增量推理 → 生成报告 → 打开看板」。
- **自包含看板**：生成的 `data/report.html` 内嵌全部数据，双击即开，也可单独发给别人（无需数据文件、无需拖拽）。
- **统计历史信息并支持局外复盘，不影响游戏体验**：只读取游戏保存的 `.run` 存档，事后离线分析，不注入游戏、不改变任何游戏行为。
- **全版本历史覆盖**：从 v0.98.x 到 v0.115.x 的历史对局都能一并复盘（卡片 ID 跨版本稳定），换版本也不会丢老存档。
- **六类决策全覆盖**：抓牌、事件、选遗物、选药水、休息站、商店都会评判（含开局选强化、商店买牌/买遗物/买药水/删牌）。
- **事件资料更完整**：事件详情显示原文、类型、触发条件和机制说明，选项卡片直接显示效果；当前词表的 63 个普通事件已全部覆盖，10 个没有 INITIAL 页的先古/废弃事件不在这个流程里。
- **每手胜率走势**：每一手都展示整局胜率曲线，标出这一手打完之后胜率落在哪、以及最终胜负。
- **命令行中英双语**：控制台消息同时显示中文和英文；看板仍有独立语言切换。

## 安装（一次）

1. 安装《杀戮尖塔2》和 [SpireAdvisor](https://github.com/YuuLuo/spire-advisor)（它会自动搭好 Python + torch）。
2. 双击 `install.command`（macOS）/ `install.bat`（Windows；`scripts\` 下也有同名文件）—— **自动下载缺失的模型权重**（从 [YuuLuo/spirenet/releases](https://github.com/YuuLuo/spirenet/releases)，6 个约 496MB，缺几个下几个）。如果找不到 `.pt`，会弹菜单让你选择：拖入文件夹，或自动下载。

> 也可直接双击 `review.command`，首次运行发现缺权重时会自动下载。
> 若网络访问 GitHub 需代理，会复用 git 的 `http.proxy` 配置（或 `https_proxy` 环境变量）。
> Windows 下会同时识别 SpireAdvisor 的 `venv` 和它的便携版 Python（`%USERPROFILE%\.spireadvisor\py311`）。
> **可以不影响原版游戏**：装好 SpireAdvisor、首次启用一次（让它的 Python / torch 环境就绪）后，就可以在游戏内 **设置 → Mods** 取消勾选 SpireAdvisor 把它关掉，正常玩原版。复盘工具不需要 mod 处于启用状态——它只读游戏存档、用已装好的环境和权重。

## 使用（每次）

- macOS：双击 `review.command`
- Windows：双击 `review.bat`（或 `scripts\review.bat`）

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

权重目录查找：`STS2_MODELS_DIR` 最优先；否则自动探测 SpireAdvisor 的 `SpireAdvisor.config.json` 里的 `models_dir`，再回退到 SpireAdvisor 默认模型目录和 `<mods>/SpireAdvisor/models`。如果仍未找到，交互终端会给出两个选项：1 拖入含 `.pt` 的文件夹（或 `.pt` 文件），2 自动下载权重；选择结果会记在 `~/.spireadvisor/sts2-review.json`。

## 致谢

- B站用户 **剁椒也太辣了吧**：反馈「?」节点复盘楼层截断、删牌 AI 首选推荐错牌、Windows 一键启动共三个问题。

## 许可证

本项目代码：MIT。

- 推理服务代码（`third_party/spire-advisor/`）：MIT © 2026 YuuLuo，来自 [YuuLuo/spire-advisor](https://github.com/YuuLuo/spire-advisor)。
- SpireNet 模型权重：见 [YuuLuo/spirenet](https://github.com/YuuLuo/spirenet)，运行时从 Releases 下载，**不入库**。
- 中文卡名 / 事件译名（`vocab/fair-localization-zhs.json`）：版权归 Mega Crit Games，仅供学习研究使用。

开发文档：[ARCHITECTURE.md](docs/ARCHITECTURE.md)；事件资料维护请见 [EVENT_WORKFLOW.md](docs/EVENT_WORKFLOW.md)。
