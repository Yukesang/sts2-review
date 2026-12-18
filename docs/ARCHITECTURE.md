# 架构与维护文档

> 面向接手/维护本项目的开发者。README 是给**用户**看的；本文是给**开发者**看的。
> 正文只写「代码里推不出来的领域知识」；能从代码读出来的只给指针，不复制代码。

**维护约定（改代码时同步本文）**

- 改了决策分类 → 更新「§3 决策类型与分类规则」
- 改了帧编码 → 更新「§5 帧编码」
- 改了状态重建 → 更新「§6 状态重建的坑」
- 换词表 / 升级 SpireAdvisor → 更新「§7 SpireAdvisor 依赖与词表」
- 改了命令行 / 环境变量 / 发版流程 → 更新「§8 工作流与发布」

---

## 1. 总览

`sts2-review` 用 [SpireNet](https://github.com/YuuLuo/spirenet) AI 判断《杀戮尖塔2》里每一处决策是否正确：读取本机 `.run` 存档 → 本地推理 → 生成自包含复盘看板。

模块职责（各文件 `__doc__` 有更细说明，以下只一句话）：

| 文件 | 职责 |
| --- | --- |
| `review.py` | 一键入口：启动服务 → 推理 → 后处理 → meta → 报告 → 打开 |
| `reviewer/config.py` | 路径探测（去硬编码）+ 环境变量覆盖 |
| `reviewer/reconstruct.py` | `.run` → 决策点列表 + 状态重建（**决策分类在这里**） |
| `reviewer/tables.py` | 决策点 → 16 个 frame 基础表（**通用编码器在这里**） |
| `reviewer/frame_encode.py` | 16 表 → OBS frame 二进制 |
| `reviewer/pipeline.py` | 批量推理，产出 `reviews/*.jsonl` |
| `reviewer/postprocess.py` | 就地补中英双语标签 + event_vars + start_time |
| `reviewer/meta.py` | 生成 `meta.json`（卡/遗物/药水/事件 中英名+描述） |
| `reviewer/report.py` | `data/` → 自包含 `report.html` |
| `reviewer/vocab.py` | 词表加载 |
| `reviewer/weights.py` | 权重下载 |
| `viewer/review_viewer.html` | 单文件看板（对局复盘 / 统计 / 卡牌偏好） |

## 2. 数据流

```
review.py
 ├─ start_server()              # 47802 未监听则启动 advisor_server.py
 ├─ pipeline.run()              # 扫 .run → 按角色分组 → 逐个 process_run（增量：跳过已处理局；同角色连续跑减少模型重载）
 │    └─ process_run()
 │         ├─ RunReconstructor(run).reconstruct()   # .run → 决策点（§3/§4/§6）
 │         ├─ StateToTables.build(point)            # 决策点 → 16 表（§5）
 │         ├─ build_decision_frame()                # 16 表 → frame 字节
 │         ├─ client.infer(seq, run_id, frame)      # frame → policy/logit/pwin
 │         └─ 写 data/reviews/<run_id>.jsonl
 ├─ postprocess.run()           # 就地补标签（中英双语，见 §5 末）
 ├─ meta.run()                  # 写 data/meta.json
 └─ report.build_report()       # data/ → data/report.html（数据内联）
```

- 推理服务是 **长驻后台进程**：`advisor_server.py`（连 `127.0.0.1:47802`），由 `review.py` 自动拉起并复用。
- 指标只用 `policy`（即 delta_logit），不用 pwin（pwin 仅在 UI 展示）。

## 3. 决策类型与分类规则

一个**房间**可以产出**多个决策点**（这是 v0.2.0 的核心改动：之前「一房间一决策、只认 2 种」）。

7 类决策：

| kind | 触发字段 | 说明 |
| --- | --- | --- |
| `card_reward` | `card_choices` | 抓牌/选牌：战斗奖励、事件选牌、开局选牌 |
| `event` | `event_choices` | 普通事件（含分页 `.options.` 特殊事件） |
| `relic_choice` | `ancient_choice` / `relic_choices`(>1 项) | 选遗物 |
| `potion_choice` | `potion_choices` | 选药水（战斗奖励、开局；含「跳过」） |
| `rest_site` | `rest_site_choices` | 休息站（回血/锻造/冥想…） |
| `shop` | `map_point_type == "shop"` | 商店（多选：买牌/买遗物/买药水；删牌另走 `card_select`） |
| `card_select` | `upgraded_cards` / `cards_removed` / `cards_transformed` | 第二屏「选牌」：强化哪张 / 删哪张 / 变哪张 |

分类优先级（`reconstruct.py::_decisions`，**顺序不能乱**）：

1. `map_point_type == "shop"` → 产出一个 `shop` 决策（多选：买牌/遗物/药水；删牌由第 7 步的 `card_select` 单独产出）。
2. `ancient_choice` 存在 → `relic_choice`（**永远 3 件遗物、选 1**）。此时同房间的 `event_choices` / `relic_choices` 是**同一选择的冗余记录**，跳过。
3. 否则：`event_choices` → `event`；`relic_choices`（>1 项）→ `relic_choice`。
4. `card_choices` → `card_reward`。
5. `potion_choices` → `potion_choice`。
6. `rest_site_choices` → `rest_site`。
7. **所有房间最后统一追加**第二屏 `card_select`（见下）。

要点：

- **`ancient_choice` 不只开局**：先古事件出现于 floor 1（EVENT.NEOW 选强化）以及第 17/18、32/34 层一带的多种先古事件（OROBAS、VAKUU、DARV、PAEL、TEZCATARA、NONUPEIPE、TANX 等），都是「选 1/3 遗物」。
- **「三个开局事件」** = Neow 房间可能同时有 `ancient_choice`（选遗物）+ `card_choices`（选牌）+ `potion_choices`（选药水），各是独立决策。旧版 bug 就是把 `card_choices` 优先判成抓牌，把选遗物丢了。
- 先古房间的 `event_choices` 固定 1 条（冗余）；普通事件也可能有 `relic_choices`（事件给的选遗物），所以 >1 项才当决策。
- 商店 `player_pick` 是**列表**（买了哪些件）；删牌是 `card_select`/`removal` 单 id，其余也是单 id。

**第二屏「选牌」`card_select`**（`reconstruct.py::_card_select_decisions`）：

- 游戏里「先选动作 → 再选哪张牌」是**两屏**，第一屏是上面的 6 类之一，第二屏是 `card_select`。存档只记录**结果**（`upgraded_cards`/`cards_removed`/`cards_transformed`），不记录候选集合，所以候选靠状态重建**从决策前牌组派生**。
- 子类型 `sub` → `CardSelectSub`：`upgrade`→`DECK_UPGRADE`（候选 = 未满级的牌，查 catalog `max_upgrade_level`）、`removal`→`DECK_REMOVAL`（候选 = 全部牌）、`transform`→`DECK_TRANSFORM`（候选 = 全部牌）。
- **房间白名单**：只在 `rest_site`/`shop`/`unknown`/`ancient`/`treasure` 生成；`monster`/`elite`/`boss` 的 `cards_removed`/`upgraded_cards` 是战斗内被动效果，**不是决策屏**，白名单天然排除。
- 每个结果 id 生成一个**单选**决策（`SEL_MIN=SEL_MAX=1`）。
- **被动结算过滤（数据驱动，一劳永逸）**：结果字段里混着「游戏自动结算」，不能当玩家决策。`_card_select_decisions` 里用两道判据剔除：
  1. **`props` 判据**（`_has_passive_prop`）：`cards_removed`/`cards_transformed` 条目带 `props.ints`（机制标记）→ 被动。已覆盖：藏宝图 `SPOILS_MAP`(SpoilsActIndex)、负罪 `GUILTY`(CombatsSeen)、寻龙尺 `DOWSING`(RoomsEntered)。主动删/变的条目不带 props，零误伤；未来新被动机制只要照旧打 props 标记即自动覆盖。
  2. **自动升级遗物判据**（`_passive_upgrade` + `AUTO_UPGRADE_RELICS` 集合）：`upgraded_cards` 无 props 标记，但「拾起即随机升级、不弹选牌屏」的遗物（`WAR_PAINT`/`WHETSTONE`/`SAND_CASTLE`/`YUMMY_COOKIE`）触发的是被动升级，整房剔除。手动选牌遗物（`POMANDER`/`PRECISE_SCISSORS` 等）**保留**决策。新增同类遗物只加一个名字。
  - 效果：全量剔除 101 个误识别决策（upgrade −89 / removal −10 / transform −2）。

**多步流程的呈现（诚实降级到单帧粒度）**：模型是单步 argmax，不做多步 rollout，所以两类多步流程按「玩家最终结果 + 模型单帧偏好」呈现，并小字申明：
- **商店**（多选，约 54/396 是多件）：呈现玩家最终买了哪些（`player_pick_id` 列表）+ 模型对本屏每件货架的完整 logit 排序；`verdict` 按「AI 首选是否 ∈ 玩家集合」判，不推演「买一件后金币/货架变化」。
- **多页事件**（约 113 个）：`event_choices` 有多条时，`reconstruct.py` 记录完整 `event_trail`（按顺序的所有 `title.key`），但只把**第一屏**编码进 frame 供模型评估；看板显示完整轨迹 + 「仅评估第一屏」小字。

## 4. `.run` 数据结构

游戏存档 `*.run`（JSON）的层次：

```
run
 ├─ players[0]                 # 单人局；deck / relics 带 floor_added_to_deck
 ├─ map_point_history          # 幕数组
 │    └─ 每幕 = 房间数组
 │         └─ 房间 { map_point_type, rooms:[{model_id, room_type}], player_stats:[ps] }
```

- `map_point_type`：`monster` / `unknown`(事件) / `rest_site` / `elite` / `shop` / `ancient`(先古) / `treasure`(宝箱) / `boss`。
- `rooms[].model_id`：如 `EVENT.NEOW`、`ENCOUNTER.SLIMES_WEAK`；商店/休息站通常是 `?`。
- `player_stats[0]` 关键字段（列表字段才有意义）：

| 字段 | 含义 |
| --- | --- |
| `card_choices` | 选牌（`card.id` + `was_picked`） |
| `cards_gained` | 本房间获得的卡（无升级信息，默认 0 级） |
| `cards_removed` / `cards_transformed` | 删牌 / 变牌 |
| `upgraded_cards` / `downgraded_cards` | 升级 / 降级的卡 id |
| `ancient_choice` | 选 1/3 遗物（`TextKey` + `title.table` + `was_chosen`） |
| `event_choices` | 事件选择（`title.key` + `title.table`；分页事件 key 含 `.options.`） |
| `relic_choices` | 遗物选择（`choice` + `was_picked`） |
| `potion_choices` | 药水选择（`choice` + `was_picked`） |
| `rest_site_choices` | 休息站选择（字符串列表，如 `["SMITH"]`，多选时 >1 项） |
| `bought_relics` / `bought_colorless` / `bought_potions` | 商店购买结果 |
| `relics_removed` | 移除的遗物 |
| `potion_used` / `potion_discarded` | 用掉/丢弃的药水 |
| `current_hp` / `max_hp` / `current_gold` / `gold_spent` / `gold_gained` | 状态 |

**字段间关系（关键，容易踩）**：

- 战斗奖励：`cards_gained` = 选中的那张卡（与 `card_choices[was_picked=true]` **重复**）。
- 商店：`card_choices`/`relic_choices`/`potion_choices` 是「货架」（`was_picked`=买了），`cards_gained`/`bought_*` 是「结果」。
- 先古房间：`ancient_choice`(3 件) + `event_choices`(1 条) + `relic_choices`(1 条) 是**同一选择的三份记录**。
- `floor_added_to_deck`：起始卡/遗物是 1（不是 0），Neow 给的也记 1 —— 这就是「基础状态排除」的根源（见 §6）。

## 5. 帧编码

喂给 SpireNet 的 OBS frame 是通用机制，不逐类特殊处理：

- `GLOBAL[KIND]`：决策类型。
- `OPTIONS` 表：每选项一行（`OptionKind` + `KEY_ID` + `PRICE` + `REF_TABLE`/`REF_ROW`）。
- `ACTIONS` 表：每动作一行（`Verb` + `SRC_TABLE`/`SRC_ROW`）。
- 被 offer 的卡/遗物/药水放进 `CARDS`/`RELICS`/`POTIONS` 表的 `OFFER` 区。

kind → 编码映射（`tables.py::build`）：

| kind | Kind | OptionKind | Verb |
| --- | --- | --- | --- |
| `card_reward` | CARD_REWARD | CARD_REWARD_ALT（跳过，KEY=SKIP） | PICK_OFFER_CARD |
| `event` | EVENT | EVENT_OPTION | CHOOSE_OPTION |
| `relic_choice` | EVENT | EVENT_OPTION（REF→RELICS） | CHOOSE_OPTION |
| `potion_choice` | REWARD | REWARD_ITEM（KEY=RewardType.Potion，REF→POTIONS） | CHOOSE_OPTION（+ PROCEED 跳过；满槽补 DISCARD_POTION） |
| `rest_site` | REST | REST_OPTION | CHOOSE_OPTION |
| `shop` | SHOP | SHOP_ENTRY（REF + PRICE） | CHOOSE_OPTION（+ PROCEED 离开） |
| `card_select` | CARD_SELECT | —（候选进 CARDS `CHOICE` 区） | SELECT_CARD |

几个必须知道的点：

- **商店价格**：`.run` 没有逐件价格。遗物用 catalog `merchant_cost`（精确）；卡/药水按稀有度近似（卡 Common/Uncommon/Rare ≈ 50/75/150，药水 ≈ 48/72/96）。删牌走 `card_select`/`removal`（无价格），不进商店价格编码。
- **休息站排除 MEND**：`MEND`（联机「治疗队友」）在单人局无法编码——模型 tokenize 有 `target != seat` 断言，单座位时必然失败。故从 rest 候选里排除；其余 HEAL/SMITH/DIG/COOK/HATCH/LIFT/CLONE/EVOLVE/KINDLE/RESTORE 正常。
- **药水奖励用 REWARD，不是 EVENT**：战斗奖励的药水是 `Kind.REWARD` 屏，`OptionKind.REWARD_ITEM` + `KEY_ID=RewardType.Potion`（vocab id 5）+ `REF→POTIONS`，跳过 = `Verb.PROCEED`。曾误用 EVENT，policy 走错分支、把药水当事件选项评估，导致「有空位也不拿」。
- **满槽补 DISCARD_POTION**：当 `owned >= slots`（药水槽满）时，额外给每个已拥有药水补一个 `Verb.DISCARD_POTION` 动作行（SRC→POTIONS 表对应行），使动作空间与训练分布一致——SpireAdvisor `cycle.py::dominated_potion_discard_rows` 判定「REWARD 屏有药水 offer 时丢弃是合法、非支配的」。pipeline 把这些行映射成 `DISCARD.POTION.X` 候选（label「丢弃·X」）。槽未满时不补（空槽丢药水无意义，会被支配）。
- **`card_select` 编码**：`GLOBAL[KIND]=CARD_SELECT` + `GLOBAL[KIND_SUB]=CardSelectSub` + `SEL_MIN/SEL_MAX=1`；候选牌进 `CARDS` 表 `Zone.CHOICE`（pos 0..N-1），每个候选一个 `ACTIONS` 行 `SELECT_CARD`。policy 输出 = 每行一个 logit，最高分即「该选哪张」。
- **删牌规则基准（removal-ratings.json）**：`removal` 子类型额外给每个候选打 `removal_class`（诅咒/初始打击/初始防御/其他）+ `removal_rating`（评分），并算 `rule_pick_id` = SpireAdvisor 固定删牌规则（诅咒 > 初始打击 > 初始防御 > 最低评分，tie-break 低卡 id）的「应删牌」，作为玩家/AI 之外的规则基准。数据来自 vendored `vocab/removal-ratings.json`（700 张评分 + 分类，`dropped` 含旧名 BANISH）。注：PaelsTooth（`SEL_MAX==5` 的「吃牌返还升级」）不是永久删牌，规则不适用，属已知近似。
- **`step_id` 必须唯一（= 决策序号 seq，不是 floor）**：frame 的 `HEADER[STEP_ID]` 与 `EPISODE_ID` 组成 server 端响应缓存键。同一层有多个决策（选卡/药水/遗物…），若 `step_id=floor` 会撞缓存——第二个决策直接拿到第一个的缓存响应（曾出现「药水不拿」：其实拿到了同一层「选卡」的 4 个动作 logit）。`pipeline.py` 里用 `step_id=seq`。
- **自检**：每个 frame 用模型自带的 `proto.parse_frame` 校验（`tables.py` 自测 / pipeline 前置），保证字节合法。
- 标签（中英双语）在 `postprocess.py` 生成：卡/遗物/药水走 vocab 前缀，事件走 `events` 表，修改器开局走 `modifiers` 表，休息站走 `rest_site_ui` 表。

## 6. 状态重建的坑

`reconstruct.py` 向前回放事件，重建每个决策点的上下文（deck/relics/potions/gold/hp）。这些坑都是踩过的，**别改回去**：

1. **决策前快照**：先记 `ctx`，再应用本房间效果。否则 deck 里已经含「刚选的那张牌」。
2. **基础状态排除**：`base_floor = min(floor_added_to_deck) = 1`，但 floor1（Neow）的效果（`cards_gained`/`relic_choices`）会在回放时**重加**。所以基础卡组/遗物要排除 floor1 房间会加的项，否则遗物出现两份（曾出现的 bug）。**同时**要反向回放所有房间的 `cards_transformed(original)`/`cards_removed`，把「floor<=base_floor 但后来被移除/变换掉」的基础牌加回——否则 Neow 变换了 Strike 后，基础卡组里 Strike 全丢，后续「选牌强化/删除」的候选就缺了它。
3. **升级级别**：基础卡组一律 0 级（起始卡未升级），升级在回放中由 `upgraded_cards` 逐层应用。
4. **商店金币**：`ctx.gold = current_gold + gold_spent`（还原进店前的钱，否则模型看到的是买完后的余额）。
5. **应用顺序**：先 `cards_removed`/`cards_transformed`（变换会先移除原卡），再 `downgraded`/`upgraded`，再 `cards_gained`/`bought_colorless`，然后遗物、药水。
6. **药水槽位**：`SEATS.POTION_SLOTS` 用 `players[0].max_potion_slot_count`（默认 3，遗物可增到 4/5/7），**不要硬编码 2**。硬编码会让模型以为 2 瓶就满、有空位也不拿。

## 7. SpireAdvisor 依赖与词表

vendored 的是 `third_party/spire-advisor/`（MIT，来自 [YuuLuo/spire-advisor](https://github.com/YuuLuo/spire-advisor)）。

- **只 vendor 了 `server/`（模型 + 推理服务），没有 `mod/`（C# ObsEncoder，游戏内 mod）**。所以「把状态编成 frame」这层是我们自己用 Python 写的（`tables.py` + `frame_encode.py`），不是复用现成宿主代码。
- 架构分工：`Game(C# ObsEncoder) → OBS frame → TCP 47802 → Python(Tokenizer + SpireNet + UXGuard)`。我们只实现「状态→frame」这一段，其余（Tokenizer/SpireNet/推理/`parse_frame` 校验）都复用 vendored 代码。
- 模型权重：19M EMA，6 角色（Ironclad/Silent/Defect/Regent/Necrobinder/Fool），运行时下载、不入库。目录自动探测顺序：`STS2_MODELS_DIR` > 用户拖入并记住的目录（`~/.spireadvisor/sts2-review.json`）> SpireAdvisor 的 `SpireAdvisor.config.json` 里的 `models_dir` > SpireAdvisor 默认目录（macOS `~/Library/Application Support/SpireAdvisor/models/`、Windows `%LOCALAPPDATA%\SpireAdvisor\models\`）> 本地 `mods/SpireAdvisor/models/`。都找不到时，交互终端会提供「1 拖入含 `.pt` 的文件夹/文件」或「2 自动下载权重」的选择。
- **词表 pinned v0.115.0**（`vocab/`）。后果：v0.98~v0.114 旧版本里改名/删除的卡（如 `FOLLOW_THROUGH`、`SCARE`、`IRONCLAD`/`REGENT` 遗物）不在词表，会显示原始英文 ID——这是词表固定带来的已知限制，不是 bug。若要补，加一张「旧名→新名」映射即可。

## 8. 工作流与发布

**命令**（`review.py`，用 SpireAdvisor 的 Python 跑；支持 venv 与 Windows 便携版 py311）：

| 命令 | 作用 |
| --- | --- |
| `python review.py` | 增量：只处理新局 |
| `python review.py --force` | 忽略增量，全量重跑 |
| `python review.py --limit N` | 只跑最新 N 局（测试） |
| `python review.py --no-open` | 不自动打开浏览器 |
| `python review.py --skip-infer` | 跳过推理，只重做后处理+meta+报告 |

**环境变量**（可选覆盖）：`STS2_SAVES_DIR` / `STS2_VOCAB_DIR` / `STS2_MODELS_DIR` / `STS2_PYTHON` / `STS2_DATA_DIR` / `STS2_PORT`。

**网络**：`github.com` 直连超时，需 Clash 代理 `127.0.0.1:7897`（`git config http.proxy` 或 push 时 `-c http.proxy=...`）；`api.github.com` 直连可用。

**发版流程**：

1. 改 `README.md` + `README.zh-CN.md` 的版本号与特性。
2. `git commit` → `git tag vX.Y.Z` → `git push origin main --tags`（走代理）。
3. 用 GitHub API 建 release（token 在 macOS keychain，`git credential fill` 可取）：POST `/repos/Yukesang/sts2-review/releases`，附 `tag_name`/`name`/`body`。
