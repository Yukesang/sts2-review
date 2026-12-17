#!/usr/bin/env python3
"""tables：把重建出的决策点状态映射成 frame 的 16 个基础表（通用编码器）。

每个决策点 = 一种 Kind + 一组候选（OPTIONS/ACTIONS）+ offer 到的卡/遗物/药水。
kind → (Kind, OptionKind, Verb) 的映射：

  card_reward  → CARD_REWARD / CARD_REWARD_ALT + PICK_OFFER_CARD
  event        → EVENT        / EVENT_OPTION   + CHOOSE_OPTION
  relic_choice → EVENT        / EVENT_OPTION   + CHOOSE_OPTION（REF→RELICS）
  potion_choice→ REWARD       / REWARD_ITEM    + CHOOSE_OPTION（REF→POTIONS，满槽补 DISCARD_POTION）
  rest_site    → REST         / REST_OPTION    + CHOOSE_OPTION
  shop         → SHOP         / SHOP_ENTRY     + CHOOSE_OPTION（+ PROCEED 离开）
  card_select  → CARD_SELECT  / SELECT_CARD（强化/移除/变换，候选进 Zone.CHOICE）

地图/VARS/trailer 置空（spike 已证明不影响 AI 对局外决策的推荐）。
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import config  # noqa: F401

from spire.schema import (  # noqa: E402
    G, Kind, Table, Verb, Zone, ItemZone, OptionKind, ActionCol, CardCol, SeatCol,
    OptionCol, N_COLS, CardSelectSub, SelFlag,
)
from .frame_encode import build_frame  # noqa: E402
from .reconstruct import RunReconstructor  # noqa: E402

# 卡/药水稀有度 → 商店近似价格（.run 无逐件价格，遗物用 catalog 精确 merchant_cost）
CARD_RARITY_PRICE = {"Starter": 45, "Common": 50, "Uncommon": 75, "Rare": 150, "Special": 150}
POTION_RARITY_PRICE = {"Common": 48, "Uncommon": 72, "Rare": 96}
REMOVAL_BASE_PRICE = 75


class StateToTables:
    """把重建出的决策点状态映射成 frame 的 16 个基础表。"""

    def __init__(self, vocab_dir: Path):
        vocab_dir = Path(vocab_dir)
        self.v = json.loads((vocab_dir / "vocab.json").read_text(encoding="utf-8"))
        self.cat = json.loads((vocab_dir / "catalog.json").read_text(encoding="utf-8"))
        self._idx = {c: {n: i for i, n in enumerate(d["entries"])} for c, d in self.v["categories"].items()}
        self._card_cost = self._build_card_cost()
        self._card_rarity: dict[int, str] = {}
        self._relic_cost: dict[int, int] = {}
        self._potion_rarity: dict[int, str] = {}
        self._max_upgrade: dict[int, int] = {}
        self._build_catalog()
        self._removal = self._load_removal_ratings(vocab_dir)
        # 事件选项本地化表（用于补全普通事件的选项）
        self.events_tbl = {}
        loc_path = Path(vocab_dir) / "fair-localization-zhs.json"
        if loc_path.is_file():
            loc = json.loads(loc_path.read_text(encoding="utf-8"))
            self.events_tbl = loc.get("tables", {}).get("events", {})

    def _build_card_cost(self) -> dict[int, int]:
        cost = {}
        cat = self.cat["categories"].get("card", {})
        for cid, entries in cat.items():
            if isinstance(entries, list) and entries:
                e = entries[0]
                cost[int(cid)] = int(e.get("energy_cost", -1))
        return cost

    def _build_catalog(self) -> None:
        cat = self.cat["categories"]
        for cid, entries in cat.get("card", {}).items():
            if isinstance(entries, list) and entries:
                self._card_rarity[int(cid)] = entries[0].get("rarity", "Common")
                self._max_upgrade[int(cid)] = int(entries[0].get("max_upgrade_level", 0))
        for rid, e in cat.get("relic", {}).items():
            if isinstance(e, dict):
                self._relic_cost[int(rid)] = int(e.get("merchant_cost", -1))
        for pid, e in cat.get("potion", {}).items():
            if isinstance(e, dict):
                self._potion_rarity[int(pid)] = e.get("rarity", "Common")

    def _load_removal_ratings(self, vocab_dir: Path) -> dict:
        """读 removal-ratings.json（SpireAdvisor 的删牌固定规则表），失败返回空 dict。"""
        p = Path(vocab_dir) / "removal-ratings.json"
        if not p.is_file():
            return {}
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return {
            "curses": set(r.get("curses", [])),
            "strike": {k: set(v) for k, v in (r.get("strike") or {}).items()},
            "defend": {k: set(v) for k, v in (r.get("defend") or {}).items()},
            "ratings": dict(r.get("ratings", {})),
        }

    def cid(self, cat: str, name: str) -> int:
        return self._idx[cat].get(name, 1)  # 1 = <UNK>

    def max_upgrade(self, name: str) -> int:
        """卡名字符串（可带 CARD. 前缀）→ 可升到的最大级；未知卡返回 0（不可升）。"""
        n = name.split(".", 1)[1] if name.startswith("CARD.") else name
        return self._max_upgrade.get(self.cid("card", n), 0)

    @staticmethod
    def _bare_name(name: str) -> str:
        for p in ("CARD.", "RELIC.", "POTION.", "CHARACTER."):
            if name.startswith(p):
                return name[len(p):]
        return name

    def removal_class(self, name: str, character: str = "") -> str:
        """删牌候选的类别：curse / strike / defend / other（按 removal.py 规则）。"""
        n = self._bare_name(name)
        rem = self._removal
        if n in rem.get("curses", set()):
            return "curse"
        char = self._bare_name(character) if character else ""
        if n in rem.get("strike", {}).get(char, set()):
            return "strike"
        if n in rem.get("defend", {}).get(char, set()):
            return "defend"
        return "other"

    def removal_rating(self, name: str) -> int:
        """删牌评分（removal-ratings.json）；未知卡返回 -1。"""
        n = self._bare_name(name)
        return int(self._removal.get("ratings", {}).get(n, -1))

    def removal_rule_choice(self, character: str, names: list[str]) -> str | None:
        """按 SpireAdvisor 删牌固定规则返回「应删的卡」：诅咒 > 初始打击 > 初始防御 > 最低评分。"""
        if not names:
            return None
        char = self._bare_name(character) if character else ""
        curses = self._removal.get("curses", set())
        strike = self._removal.get("strike", {}).get(char, set())
        defend = self._removal.get("defend", {}).get(char, set())
        ratings = self._removal.get("ratings", {})
        rank = {"curse": 0, "strike": 1, "defend": 2, "other": 3}

        def key(n):
            nm = self._bare_name(n)
            if nm in curses:
                cls = "curse"
            elif nm in strike:
                cls = "strike"
            elif nm in defend:
                cls = "defend"
            else:
                cls = "other"
            rating = ratings.get(nm, 3) if cls == "other" else 0
            return (rank[cls], rating, self.cid("card", nm), nm)

        return min(names, key=key)

    def card_id(self, full: str) -> int:
        name = full.split(".", 1)[1] if full.startswith(("CARD.", "RELIC.", "POTION.", "CHARACTER.")) else full
        cat = "card" if full.startswith("CARD.") else ("relic" if full.startswith("RELIC.") else "potion")
        return self.cid(cat, name)

    def _seat_row(self, ctx, character) -> list[int]:
        row = [0] * N_COLS[Table.SEATS]
        row[SeatCol.SEAT] = 0
        row[SeatCol.CHARACTER_ID] = self.cid("character", character.split(".", 1)[1] if character.startswith("CHARACTER.") else character)
        row[SeatCol.PRIVATE_VISIBLE] = 1
        row[SeatCol.ALIVE] = 1
        row[SeatCol.HP] = int(ctx["hp"] or 0)
        row[SeatCol.MAX_HP] = int(ctx["max_hp"] or 0)
        row[SeatCol.GOLD] = int(ctx["gold"] or 0)
        row[SeatCol.POTION_SLOTS] = int(ctx.get("potion_slots", 3))
        row[SeatCol.ENERGY] = -1
        row[SeatCol.MAX_ENERGY] = 3
        row[SeatCol.DECK_COUNT] = len(ctx["deck"])
        return row

    def _card_row(self, zone, pos, count, cid, upgrade: int = 0) -> list[int]:
        row = [0] * N_COLS[Table.CARDS]
        row[CardCol.ZONE] = zone
        row[CardCol.SEAT] = 0
        row[CardCol.POS] = pos
        row[CardCol.COUNT] = count
        row[CardCol.CARD_ID] = cid
        row[CardCol.UPGRADE_LEVEL] = upgrade
        row[CardCol.ENERGY_COST] = self._card_cost.get(cid, -1)
        row[CardCol.ENERGY_COST_COLOR] = 0
        row[CardCol.STAR_COST] = -1
        row[CardCol.KEYWORD_BITS] = 0
        row[CardCol.ENCHANT_ID] = 0
        row[CardCol.ENCHANT_AMOUNT] = -1
        row[CardCol.AFFLICTION_ID] = 0
        row[CardCol.VAR_OFF] = -1
        row[CardCol.VAR_CNT] = 0
        row[CardCol.LINK_ROW] = -1
        row[CardCol.AUX] = -1
        return row

    def _relic_row(self, zone, pos, rid, status=2) -> list[int]:
        # RELICS: [SEAT, ZONE, POS, RELIC_ID, COUNTER, STATUS, FLAGS, VAR_OFF, VAR_CNT]
        return [0, zone, pos, self.card_id(rid), -1, status, 0, -1, 0]

    def _potion_row(self, zone, slot, pid) -> list[int]:
        # POTIONS: [SEAT, ZONE, SLOT, POTION_ID, FLAGS, VAR_OFF, VAR_CNT]
        return [0, zone, slot, self.card_id(pid), 0, -1, 0]

    def _opt_row(self, opt_kind, *, key_id=0, pos=0, price=-1, amount=-1, ref_table=-1, ref_row=-1) -> list[int]:
        row = [0] * N_COLS[Table.OPTIONS]
        row[OptionCol.KIND] = opt_kind
        row[OptionCol.SEAT] = 0
        row[OptionCol.POS] = pos
        row[OptionCol.KEY_ID] = key_id
        row[OptionCol.FLAGS] = 0
        row[OptionCol.PRICE] = price
        row[OptionCol.AMOUNT] = amount
        row[OptionCol.REF_TABLE] = ref_table
        row[OptionCol.REF_ROW] = ref_row
        row[OptionCol.GROUP] = -1
        row[OptionCol.VAR_OFF] = -1
        row[OptionCol.VAR_CNT] = 0
        row[OptionCol.REF_OFF] = -1
        row[OptionCol.REF_CNT] = 0
        return row

    def expanded_candidates(self, point: dict) -> list:
        """普通事件：从本地化补全该页全部可用选项（排除 LOCKED）。其余类型原样返回。"""
        cands = point["candidates"]
        if point["kind"] == "event" and len(cands) == 1 and ".options." in cands[0]["id"]:
            key = cands[0]["id"]
            prefix = key.rsplit(".options.", 1)[0] + ".options."
            opts = [k for k in self.events_tbl
                    if k.startswith(prefix) and k.endswith(".title") and "LOCKED" not in k]
            if len(opts) > 1:
                return [{"id": k, "table": "events", "chosen": (k == key)} for k in opts]
        return cands

    # ---- 选项/offer 构建 ----
    def _key_id(self, cat: str, name: str) -> int:
        return self._idx.get(cat, {}).get(name, 1)

    def _price_of(self, c: dict) -> int:
        """候选的商店价格：遗物用 merchant_cost，卡/药水用稀有度近似。"""
        sec = c.get("section")
        if sec == "relic":
            rid = self.cid("relic", c["id"].split(".", 1)[1] if c["id"].startswith("RELIC.") else c["id"])
            return self._relic_cost.get(rid, 150)
        if sec == "card":
            cid2 = self.cid("card", c["id"].split(".", 1)[1] if c["id"].startswith("CARD.") else c["id"])
            return CARD_RARITY_PRICE.get(self._card_rarity.get(cid2, "Common"), 50)
        if sec == "potion":
            pid = self.cid("potion", c["id"].split(".", 1)[1] if c["id"].startswith("POTION.") else c["id"])
            return POTION_RARITY_PRICE.get(self._potion_rarity.get(pid, "Common"), 48)
        if sec == "removal":
            return REMOVAL_BASE_PRICE
        return -1

    def _offer_ref(self, c: dict, pos, card_rows, relic_rows, potion_rows):
        """为候选建 offer 行，返回 (ref_table, ref_row, key_id)。"""
        tid = c["id"]
        t = c.get("table") or c.get("section")
        if t in ("cards", "card"):
            name = tid.split(".", 1)[1] if tid.startswith("CARD.") else tid
            cid2 = self.cid("card", name)
            idx = len(card_rows)
            card_rows.append(self._card_row(Zone.OFFER, idx, 1, cid2))
            return Table.CARDS, idx, 0
        if t in ("relics", "relic"):
            name = tid.split(".", 1)[1] if tid.startswith("RELIC.") else tid
            idx = len(relic_rows)
            relic_rows.append(self._relic_row(ItemZone.OFFER, idx, "RELIC." + name))
            return Table.RELICS, idx, 0
        if t in ("potions", "potion"):
            name = tid.split(".", 1)[1] if tid.startswith("POTION.") else tid
            idx = len(potion_rows)
            potion_rows.append(self._potion_row(ItemZone.OFFER, idx, "POTION." + name))
            return Table.POTIONS, idx, 0
        if t == "rest":
            return -1, -1, self._key_id("rest_option", tid)
        if t == "events":
            key = tid[:-6] if tid.endswith(".title") else tid
            return -1, -1, self._key_id("event_option_key", key)
        return -1, -1, 0

    # ---- 主编码 ----
    def build(self, point: dict) -> list:
        """point: run_reconstruct 的一个决策点。返回 16 个基础表（None=空）。"""
        ctx = point["ctx"]
        character = point.get("character", "DEFECT")
        kind = point["kind"]
        tables = [None] * 16

        # SEATS
        tables[Table.SEATS] = [self._seat_row(ctx, character)]

        # CARDS 卡组（多集）/ RELICS / POTIONS（已拥有）
        deck = Counter(ctx["deck"])
        card_rows = []
        for name, cnt in sorted(deck.items()):
            base = name.rstrip("+")
            card_rows.append(self._card_row(Zone.DECK, -1, cnt, self.card_id(base), upgrade=len(name) - len(base)))
        relic_rows = [self._relic_row(ItemZone.OWNED, i, r) for i, r in enumerate(ctx["relics"])]
        potion_rows = [self._potion_row(ItemZone.OWNED, i, p) for i, p in enumerate(ctx["potions"])]

        cands = self.expanded_candidates(point)
        option_rows: list[list[int]] = []
        action_rows: list[list[int]] = []

        if kind == "card_reward":
            # skip 选项（CARD_REWARD_ALT SKIP）
            option_rows.append(self._opt_row(OptionKind.CARD_REWARD_ALT, key_id=self._key_id("card_reward_alt", "SKIP")))
            action_rows.append([Verb.CHOOSE_OPTION, 0, Table.OPTIONS, 0, -1, 0, 0])
            offer_start = len(card_rows)
            for i, c in enumerate(cands):
                name = c["id"].split(".", 1)[1] if c["id"].startswith("CARD.") else c["id"]
                card_rows.append(self._card_row(Zone.OFFER, offer_start + i, 1, self.cid("card", name)))
                action_rows.append([Verb.PICK_OFFER_CARD, 0, Table.CARDS, offer_start + i, -1, 0, 0])
        elif kind == "potion_choice":
            # 药水奖励：每个药水一个 REWARD_ITEM(KEY=Potion, REF→POTIONS)，+ PROCEED 跳过
            for i, c in enumerate(cands):
                ref_t, ref_r, _ = self._offer_ref(c, i, card_rows, relic_rows, potion_rows)
                option_rows.append(self._opt_row(OptionKind.REWARD_ITEM, key_id=self._key_id("enum:RewardType", "Potion"),
                                                 pos=i, ref_table=ref_t, ref_row=ref_r))
                action_rows.append([Verb.CHOOSE_OPTION, 0, Table.OPTIONS, i, -1, 0, 0])
            # 跳过（离开奖励屏幕）
            action_rows.append([Verb.PROCEED, 0, -1, -1, -1, 0, 0])
            # 满槽：补「丢弃已有药水」动作（DISCARD_POTION），使动作空间与训练分布一致
            owned = len(ctx["potions"])
            slots = int(ctx.get("potion_slots", 3))
            if owned >= slots and owned > 0:
                for i in range(owned):
                    action_rows.append([Verb.DISCARD_POTION, 0, Table.POTIONS, i, -1, 0, 0])
        elif kind == "shop":
            for i, c in enumerate(cands):
                sec = c.get("section")
                key_id = self._key_id("shop_section", {
                    "card": "CHARACTER_CARD", "relic": "RELIC", "potion": "POTION", "removal": "CARD_REMOVAL",
                }.get(sec, "CHARACTER_CARD"))
                ref_t, ref_r, _ = self._offer_ref(c, i, card_rows, relic_rows, potion_rows)
                option_rows.append(self._opt_row(OptionKind.SHOP_ENTRY, key_id=key_id, pos=i,
                                                 price=self._price_of(c), ref_table=ref_t, ref_row=ref_r))
                action_rows.append([Verb.CHOOSE_OPTION, 0, Table.OPTIONS, i, -1, 0, 0])
            # 离开商店
            n = len(cands)
            option_rows.append(self._opt_row(OptionKind.SHOP_ENTRY, key_id=1, pos=n, price=-1))
            action_rows.append([Verb.PROCEED, 0, -1, -1, -1, 0, 0])
        elif kind == "card_select":
            # 选牌屏：候选牌进 Zone.CHOICE，每个候选一个 SELECT_CARD 动作
            choice_start = len(card_rows)
            for i, c in enumerate(cands):
                name = c["id"].split(".", 1)[1] if c["id"].startswith("CARD.") else c["id"]
                card_rows.append(self._card_row(Zone.CHOICE, i, 1, self.cid("card", name)))
                action_rows.append([Verb.SELECT_CARD, 0, Table.CARDS, choice_start + i, -1, 0, 0])
        else:
            # event / relic_choice / potion_choice / rest_site
            for i, c in enumerate(cands):
                ref_t, ref_r, key_id = self._offer_ref(c, i, card_rows, relic_rows, potion_rows)
                opt_kind = OptionKind.REST_OPTION if kind == "rest_site" else OptionKind.EVENT_OPTION
                option_rows.append(self._opt_row(opt_kind, key_id=key_id, pos=i, ref_table=ref_t, ref_row=ref_r))
                action_rows.append([Verb.CHOOSE_OPTION, 0, Table.OPTIONS, i, -1, 0, 0])

        tables[Table.OPTIONS] = option_rows
        tables[Table.ACTIONS] = action_rows
        tables[Table.CARDS] = card_rows
        tables[Table.RELICS] = relic_rows
        tables[Table.POTIONS] = potion_rows
        return tables


_KIND_TO_MODEL = {
    "card_reward": Kind.CARD_REWARD,
    "event": Kind.EVENT,
    "relic_choice": Kind.EVENT,
    "potion_choice": Kind.REWARD,
    "rest_site": Kind.REST,
    "shop": Kind.SHOP,
    "card_select": Kind.CARD_SELECT,
}


_CARD_SELECT_SUB = {
    "upgrade": CardSelectSub.DECK_UPGRADE,
    "removal": CardSelectSub.DECK_REMOVAL,
    "transform": CardSelectSub.DECK_TRANSFORM,
}


def build_decision_frame(point, st: StateToTables, vocab_hash, catalog_hash, step_id=0) -> bytes:
    tables = st.build(point)
    g = [0] * 64
    g[G.KIND] = int(_KIND_TO_MODEL.get(point["kind"], Kind.EVENT))
    if point["kind"] == "card_select":
        g[G.KIND_SUB] = int(_CARD_SELECT_SUB.get(point.get("sub"), CardSelectSub.DECK_GENERIC))
        g[G.SEL_MIN] = 1
        g[G.SEL_MAX] = 1
        g[G.SEL_COUNT] = 0
        g[G.SEL_FLAGS] = 0
    g[G.ASCENSION] = int(point.get("ascension", 0))
    g[G.ACT_INDEX] = int(point.get("act", 0))
    g[G.ACT_FLOOR] = int(point.get("floor", 0))
    g[G.TOTAL_FLOOR] = int(point.get("floor", 0))
    return build_frame(g, tables, vocab_hash=vocab_hash, catalog_hash=catalog_hash, episode_id=1, step_id=step_id)


if __name__ == "__main__":
    # 自测：对第一个 .run 的第一个决策点构建 frame
    files = config.find_run_files()
    if not files:
        raise SystemExit("未找到 .run 存档")
    run = json.loads(files[0].read_text(encoding="utf-8"))
    rec = RunReconstructor(run)
    points = rec.reconstruct()
    print(f"文件 {files[0].name}：{len(points)} 个决策点")
    st = StateToTables(config.vocab_dir())
    for p in points:
        try:
            frame = build_decision_frame(p, st, vocab_hash=0x82D83FD5, catalog_hash=0x94BE17D6)
            print(f"  #{p['floor']} [{p['kind']}] frame {len(frame)} 字节 OK")
        except Exception as e:
            print(f"  #{p['floor']} [{p['kind']}] 失败: {e}")
