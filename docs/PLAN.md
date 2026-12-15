# 开发计划与待讨论决策

> ⚠️ 本文是**立项初期的规划**，内容已过时（迁移清单已完成）。当前架构与维护说明见 [ARCHITECTURE.md](./ARCHITECTURE.md)。

## 现状（已在 keanzhu 的 macOS 上完整跑通）

位于老目录 `复盘系统/`，能力已验证：

| 脚本 | 作用 |
| --- | --- |
| `run_reconstruct.py` | `.run` 存档 → 决策点 + 上下文 |
| `frame_encode.py` / `m4_pipeline.py` | 状态 → SpireNet OBS frame |
| `batch_process.py` | 批量推理（连 `127.0.0.1:47802`），产出 policy/logit |
| `postprocess_all.py` | 中文标签 + event_vars + start_time |
| `gen_meta.py` | 卡/遗物/药水/事件元数据 |
| `review_viewer.html` | 单文件静态看板（3 个 tab） |
| `data/` | 162 局 `runs.jsonl` + `meta.json` + `reviews/*.jsonl`（6.3MB） |

## 硬依赖（发布前必须处理）

| 依赖 | 来源 | 许可证 | 处理方式 |
| --- | --- | --- | --- |
| 推理代码 `server/` + `spire/` | [YuuLuo/spire-advisor](https://github.com/YuuLuo/spire-advisor) | MIT | vendor 或 submodule |
| 模型权重 `.pt`（6 角色约 496MB） | [YuuLuo/spirenet/releases](https://github.com/YuuLuo/spirenet/releases) | 开源 | 运行时下载，不入库 |
| `vocab/` + `catalog` | 随 mod 分发 | MIT | 引用 mod 目录或 vendor |
| `fair-localization-zhs.json` | 从游戏 `.pck` 提取 | Mega Crit | 待讨论：入库 vs 安装时再生成 |
| `.run` 存档 | 用户本机 | 用户自有 | 自动探测 |

## 目标架构

```
sts2-review/
├── reviewer/             # Python 流水线（从老脚本重构）
│   ├── config.py         #   路径探测 + 跨平台（去硬编码）
│   ├── reconstruct.py    #   .run → 决策点
│   ├── infer.py          #   连推理服务，批量拿 policy/logit
│   ├── postprocess.py    #   中文标签 / event_vars
│   └── meta.py           #   生成 meta.json
├── viewer/
│   └── review_viewer.html  # 单文件看板
├── scripts/
│   ├── install.sh/.bat   #   首次：下权重 + 建 venv + 定位依赖
│   └── review.sh/.bat    #   一键：扫描 → 推理 → 生成 data → 打开看板
├── third_party/          # vendored SpireAdvisor server 代码（MIT）
├── docs/PLAN.md
└── README.md
```

## 傻瓜式流程（目标）

1. 用户下载 zip 解压（或 clone）。
2. 双击 `install`（首次）：自动定位游戏 / SpireAdvisor / vocab，下载权重，建 venv。
3. 双击 `review`（每次）：扫描历史 → 增量推理（只跑新局）→ 生成 `data` → 打开看板。

## 待讨论决策

| # | 决策 | 推荐 | 理由 |
| --- | --- | --- | --- |
| 1 | 平台范围 | macOS + Windows | SpireAdvisor 两者都支持；成本主要在路径探测，Windows 需实测 |
| 2 | 交付形态 | zip + 双击脚本 | 最傻瓜；GitHub 仓库放源码 |
| 3 | SpireAdvisor 依赖 | 要求先装 SpireAdvisor | 复用其 venv/torch/模型目录/推理服务，安装最轻最稳 |
| 4 | data 输出位置 | 用户数据目录 | 符合「到自己目录下」；仓库永远干净 |
| 5 | 中文译名文件 | 入库（附版权声明） | 傻瓜式开箱即用；纯文本卡名风险低 |
| 6 | 看板数据交付 | 自包含单 HTML | 双击即开；保留拖拽兜底 |

## 迁移清单（拍板后执行）

1. vendor `server/` + `spire/` 进 `third_party/`，去掉绝对 `sys.path`。
2. 写 `config.py`：自动探测游戏目录 / mod 目录 / 权重 / venv / 平台。
3. 把 7 个 `.py` 脚本重构成 `reviewer/` 包。
4. 写 `scripts/install` + `scripts/review`（一键，增量）。
5. 看板支持内嵌 `data.js`（双击即开）+ 保留拖拽。
6. 补 README + 发布流程。
