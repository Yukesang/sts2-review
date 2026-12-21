# 事件资料工作流

> 目标：在不重复抄写游戏原文的前提下，把事件补到「事件正文 + 触发条件 + 选项效果 + 运行时数值」。
> 当前已覆盖 v0.115 词表中的全部 **63 个普通事件**（含 4 个「所有阶段」事件）；10 个没有 INITIAL 页的先古/废弃事件不在这个流程里。

## 数据从哪来

按优先级取：

1. **游戏本地化**（`vocab/fair-localization-zhs.json` / `fair-localization-eng.json`）
   - 事件的标题、初始页面正文、各选项标题与选项效果，都是游戏原文，最准确且有中英两套。
   - 这些内容不要抄进 `event-details.json`，否则以后改词条要改两处。
2. **中文 wiki**（[事件导航框](https://sts2.huijiwiki.com/wiki/模板:事件导航框) 及各事件页）
   - 提供「所有阶段 / 各幕」分组、出现条件、机制说明（如药水栏冻结、再撑次数扣血等）。
3. **Spire Codex / 游戏 `.run` 样本**
   - 用来交叉核对数值范围（如「这个还是那个」的 41–68 金）和运行时变量。
   - wiki 被 Cloudflare 拦住时，可先用搜索缓存 / Spire Codex 对照；只记录能确认的内容。

来源与署名：事件原文/译文来自游戏本地化（Mega Crit，见 README 的许可说明）；分类、触发条件和机制说明参考中文灰机 wiki（CC BY-NC-SA 4.0）与 [Spire Codex](https://spire-codex.com/)，`event-details.json` 只保留整理后的事实短句，并在每条记录里保留对应 wiki 链接。

## 来源冲突与裁定

研究过程中遇到 wiki / Codex / 旧版 `.run` 数据不一致时，以本地化和中文 wiki 的当前页面为准，并在这里留档：

- `LUMINOUS_CHOIR`：wiki 出现条件是所有玩家金币 ≥149；Codex 的 100–149 是进入事件后随机降价的实际支付范围，不是出现条件。
- `WATERLOGGED_SCRIPTORIUM`：扎手海绵门槛 wiki 记为 120 金币，Codex 为 99；采用 wiki。
- `ZEN_WEAVER`：呼吸技法费用 wiki 为 25 金币，Codex 为 50；v0.114 本地 `.run` 也是 25，采用 wiki。
- `DOORS_OF_LIGHT_AND_DARK`：光之门“升级 1 张牌”与本地化、wiki 一致；Codex 仍显示“随机升级 2 张”，采用本地化/wiki。
- `FAKE_MERCHANT`：赝品池 wiki 列 10 种、Codex 列 9 种；售价 wiki 为 42–57、Codex 为 42–58；采用 wiki。
- `SHRINE_OF_THE_WARLORD` / `THERMAE_NONUPEIPE`：wiki 信息框的出现阶段为「荣耀」，navbox 归在第三阶段基础事件；`stage` 统一记为“第三阶段·荣耀”。

## 代码里怎么落地

| 文件 | 放什么 |
| --- | --- |
| `vocab/fair-localization-*.json` | 事件原文、页面正文、选项标题/描述（已有，不手改） |
| `vocab/event-details.json` | **只放增量**：`stage`、`conditions`、`notes`、`default_vars`、`wiki` |
| `reviewer/meta.py` | 把 `pages.INITIAL.description` 和 `event-details.json` 合并进 `meta.events[id]` |
| `reviewer/postprocess.py` | 把事件运行时 `event_vars` 填进候选标题（如 `放入{Rarity}药水`） |
| `viewer/review_viewer.html` | 事件标题下显示正文、分类/条件/说明；候选卡片内显示选项效果；动态占位符用「运行时值 > default_vars」填充（支持 `plural` / 条件格式，并去掉值里的富文本标记） |
| `reviewer/event_quirks.py` | 只放**会改变决策生成**的规则（随机升级/删除/变形、无选牌屏等），不要和展示资料混在一起 |

`event-details.json` 的字段：

| 字段 | 说明 |
| --- | --- |
| `stage` / `stage_en` | 出现阶段，如「所有阶段 / All acts」 |
| `conditions` / `conditions_en` | 触发条件，没有就省略 |
| `notes` / `notes_en` | 机制说明，字符串数组；一般不需要写选项效果（本地化已有；本地化缺失时可补必要描述，如 `HUNGRY_FOR_MUSHROOMS`） |
| `default_vars` | 补本地化模板里、`.run` 又没有记录的占位符。值可以是数字、布尔值，也可以是 `{ "zh": "...", "en": "..." }`；运行时 `event_vars` 优先 |
| `wiki` | 对应的中文 wiki 页面 |

## 新增一个事件

1. 先拿到事件 ID（如 `THE_FUTURE_OF_POTIONS`）。可以在 `EVENT.xxx` 节点、候选 id 的 `xxx.pages.` 前缀或本地化键里找到。
2. 查看本地化原文/选项：
   ```bash
   python3 scripts/event_info.py THE_FUTURE_OF_POTIONS --runs
   ```
   `--runs` 会统计本地 `.run` 的实际选择和变量取值，方便判断哪些占位符缺失。
3. 打开对应 wiki 事件页，对照检查：
   - 归在哪个阶段分组；
   - 出现条件；
   - 机制（是否冻结界面、是否随机选择、是否有次数/数值递增）；
   - 本地化里没写出的数值范围/固定值。
4. 只把增量写进 `vocab/event-details.json`，顺手补 `default_vars`（只补 `.run` 没记的）。
5. 如果事件会**自动**改牌（随机升级/删除/变形，没有选牌屏），在 `reviewer/event_quirks.py` 加行为规则；这是另一层，别塞进 `event-details.json`。
6. 只改展示时不需要重新推理：
   ```bash
   "$HOME/.spireadvisor/venv/bin/python" review.py --skip-infer --no-open
   ```
   会重跑 postprocess、meta、report。
7. 打开 `data/report.html` 抽查对应事件；检查动态占位符是否已填、有没有 `undefined` / 裸 `{}`。

## 当前进度

| 阶段 | 事件 | 状态 |
| --- | --- | --- |
| 所有阶段 | 滑脚木桥（`SLIPPERY_BRIDGE`）、自助指南（`SELF_HELP_BOOK`）、药水的未来？（`THE_FUTURE_OF_POTIONS`）、这个还是那个？（`THIS_OR_THAT`） | 已完成（4） |
| 第一阶段 | 传说是真的（`THE_LEGENDS_WERE_TRUE`）、沉没雕像（`SUNKEN_STATUE`） | 已完成（2） |
| 第一阶段·密林 | 丛林迷宫奇遇（`JUNGLE_MAZE_ADVENTURE`）、低语空谷（`WHISPERING_HOLLOW`）、冷光合唱团（`LUMINOUS_CHOIR`）、变形灵林谷（`MORPHIC_GROVE`）、多尼斯异鸟巢（`BYRDONIS_NEST`）、无休之处（`UNREST_SITE`）、木雕（`WOOD_CARVINGS`）、泉水（`WELLSPRING`）、混沌芳香（`AROMA_OF_CHAOS`）、真理石板（`TABLET_OF_TRUTH`）、茂密的植被（`DENSE_VEGETATION`）、蓝宝石种子（`SAPPHIRE_SEED`） | 已完成（12） |
| 第一阶段·暗港 | 光与暗的门扉（`DOORS_OF_LIGHT_AND_DARK`）、垃圾堆（`TRASH_HEAP`）、无尽传送带（`ENDLESS_CONVEYOR`）、明显有秘密的瀑布（`WATERFALL_OF_OBVIOUS_SECRETS`）、水漫缮写室（`WATERLOGGED_SCRIPTORIUM`）、深渊浴场（`ABYSSAL_BATHS`）、淹水灯塔（`DROWNING_BEACON`）、淹水金库（`SUNKEN_TREASURY`）、落难瓦皮（`WUPPY_IN_TROUBLE`）、螺旋漩涡（`SPIRALING_WHIRLPOOL`）、重拳出击（`PUNCH_OFF`） | 已完成（11） |
| 第一阶段、第二阶段 | 满屋芝士（`ROOM_FULL_OF_CHEESE`）、脑蛭（`BRAIN_LEECH`）、茶艺大师（`TEA_MASTER`） | 已完成（3） |
| 第二阶段 | 欢迎来到旺购百货（`WELCOME_TO_WONGOS`）、永恒之石（`STONE_OF_ALL_TIME`）、玩偶室（`DOLL_ROOM`）、酷刑博物馆（`MUSEUM_OF_TORTURE`） | 已完成（4） |
| 第二阶段·巢穴 | 人形洞穴之地（`FIELD_OF_MAN_SIZED_HOLES`）、修禅织网者（`ZEN_WEAVER`）、害虫杀手（`BUGSLAYER`）、巨大花卉（`COLOSSAL_FLOWER`）、灯火钥匙（`THE_LANTERN_KEY`）、灵魂嫁接者（`SPIRIT_GRAFTER`）、熔合者（`AMALGAMATOR`）、色彩哲学家（`COLORFUL_PHILOSOPHERS`）、被寄生的自动机械（`INFESTED_AUTOMATON`）、迷失鬼火（`LOST_WISP`） | 已完成（10） |
| 第二阶段、第三阶段 | 共生体（`SYMBIOTE`）、商人？？？（`FAKE_MERCHANT`）、水晶球（`CRYSTAL_SPHERE`）、药水快递员（`POTION_COURIER`）、遗物交换商（`RELIC_TRADER`）、长者兰伟德（`RANWID_THE_ELDER`） | 已完成（6） |
| 第三阶段 | 战史学家 付袭（`WAR_HISTORIAN_REPY`） | 已完成（1） |
| 第三阶段·荣耀 | 圆桌茶会（`ROUND_TEA_PARTY`）、审判（`TRIAL`）、战将神龛（`SHRINE_OF_THE_WARLORD`）、战痕累累的训练假人（`BATTLEWORN_DUMMY`）、打造时间（`TINKER_TIME`）、蘑菇饥渴（`HUNGRY_FOR_MUSHROOMS`）、诺奴佩普的浴场（`THERMAE_NONUPEIPE`）、遗忘之墓（`GRAVE_OF_THE_FORGOTTEN`）、镜中倒影 影倒中镜（`REFLECTIONS`） | 已完成（9） |
| 废弃事件 | 已删除事件（`DEPRECATED_EVENT`） | 已完成（1） |

`DEPRECATED_EVENT` 是唯一带 INITIAL 页的废弃事件；先古事件与 `DEPRECATED_ANCIENT_EVENT` 等 10 个没有 INITIAL 页的事件不在本表内。

已知边界（都是**行为层**，不是展示资料能解决的）：

- `THE_FUTURE_OF_POTIONS` 会按当前药水动态生成最多 3 个选项，当前复盘重建仍只重建存档实际选中的那一瓶。
- `SELF_HELP_BOOK` 的「离开」选项只在没有任何可附魔牌时出现；当前候选扩展仍把它和三个阅读选项一起列出。对应的附魔选牌屏（`cards_enchanted`）也尚未重建。
- `SLIPPERY_BRIDGE` / `THIS_OR_THAT` 的第一屏候选已完整，剩余差异主要在稀有事件分支的文案和机制说明。
- `cards_enchanted` 选牌屏整体尚未重建：`SELF_HELP_BOOK`、`SYMBIOTE`、`SAPPHIRE_SEED`、`WOOD_CARVINGS`、`FIELD_OF_MAN_SIZED_HOLES`、`GRAVE_OF_THE_FORGOTTEN`、`STONE_OF_ALL_TIME` 等“附魔一张牌”的选项只显示文字，不生成附魔选牌决策。
- 自动/随机改牌但没有通过 `event_quirks` 归类的选项，仍可能被重建当成选牌屏：`REFLECTIONS`（复制整副牌组、随机降级 2 张、随机升级 4 张）、`TABLET_OF_TRUTH`（解读时随机升级）、`BATTLEWORN_DUMMY`（2 档随机升级 2 张）、`ENDLESS_CONVEYOR`（「观察主厨」「香辣薄脆」随机升级）、`AMALGAMATOR`（自动移除 2 张打击/防御）、`WAR_HISTORIAN_REPY`（自动移除灯火钥匙卡）、`SPIRIT_GRAFTER`（「拒绝」升级一张牌时原牌也会出现在 `cards_removed`，会额外生成删牌决策）。
- 事件房直接进入战斗时，战斗内的卡牌变更也会落在这个事件房间里，可能被房间白名单当成选牌屏；例如 `DENSE_VEGETATION` 的「休息」后战斗记录的 `cards_removed` 会额外生成选牌决策。
- 依赖当前金币/牌组/药水/遗物状态的选项可用性仍按本地化静态列表展开（代码只过滤名称里带 `LOCKED` 的选项，不按当前状态判定）。例如 `TEA_MASTER`、`LUMINOUS_CHOIR`、`WATERLOGGED_SCRIPTORIUM`、`ZEN_WEAVER`、`ENDLESS_CONVEYOR`、`SYMBIOTE`、`WOOD_CARVINGS`、`FIELD_OF_MAN_SIZED_HOLES`、`SPIRIT_GRAFTER`、`RANWID_THE_ELDER` 等。
- 运行时动态生成或未启用的选项也没有按状态过滤：`COLORFUL_PHILOSOPHERS` 每次只随机提供 3 个已解锁且非当前角色的颜色选项，但当前候选扩展会列出本地化中所有非锁定颜色；`SPIRALING_WHIRLPOOL` 的「Reach In」与 `COLORFUL_PHILOSOPHERS` 的「平等」在 wiki 标为未实装/锁定，却因为本地化没有 `_LOCKED` 键仍会被列出。
- 多页事件（如 `CRYSTAL_SPHERE`、`ENDLESS_CONVEYOR`、`TABLET_OF_TRUTH`、`TINKER_TIME`、`MORPHIC_GROVE` 等）只评估第一屏，后续页面只记录 `event_trail`。

展示资料边界（不是行为层）：

- `HUNGRY_FOR_MUSHROOMS` 的两个选项在本地化里只有标题、没有效果描述；`event-details.json` 的机制说明里补了 wiki/Codex 核对后的效果文案。
- `DEPRECATED_EVENT` 没有中文 wiki 页面，Spire Codex 也没有条目；只按本地化与本地 `.run` 确认“已从游戏中移除”。
- 运行时字符串占位符（如 `TEA_MASTER` 的茶描述、`THERMAE_NONUPEIPE` 的浴袍/毛巾描述）来自 `.run`，按玩家游戏语言存储；报告切换语言时仍优先显示运行时值，可能出现界面语言与片段语言不一致。

后续如果要做完整的多选项候选，需要单独改重建/帧编码，不只是补资料。以上边界也写进了 `viewer` 的「已知不足与限制」。

## 为什么这个流程高效

- 本地化已经覆盖绝大多数事件正文与选项描述：**不用手工抄**，只维护差异。
- `event_vars` 优先于 `default_vars`：同一份事件资料既能显示本轮实际数值，也能在没有记录时显示 wiki 的范围/固定值。
- 展示层改动可以走 `--skip-infer`，不需要重新跑模型。
- 行为规则（如「芳香蘑菇随机升级」不要当成选牌屏）集中放在 `event_quirks.py`，不会污染展示资料。
