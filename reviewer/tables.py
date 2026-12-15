#!/usr/bin/env python3
"""m4_pipeline: .run → 状态重建 → frame 编码 → SpireNet 推理 → review 记录。

把 run_reconstruct + frame_encode + 推理服务串起来。先支持抓牌（card_reward），
事件（event）下一版补。地图/VARS/trailer 置空（spike 已证明不影响 AI 推荐）。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from . import config  # noqa: F401

from spire.schema import (  # noqa: E402
    G, Kind, Table, Verb, Zone, ItemZone, OptionKind, ActionCol, CardCol, SeatCol,
    RelicCol, PotionCol, OptionCol, N_COLS,
)
from .frame_encode import build_frame  # noqa: E402
from .reconstruct import RunReconstructor  # noqa: E402


class StateToTables:
    """把重建出的决策点状态映射成 frame 的 16 个基础表。"""

    def __init__(self, vocab_dir: Path):
        vocab_dir = Path(vocab_dir)
        self.v = json.loads((vocab_dir / "vocab.json").read_text(encoding="utf-8"))
        self.cat = json.loads((vocab_dir / "catalog.json").read_text(encoding="utf-8"))
        self._idx = {c: {n: i for i, n in enumerate(d["entries"])} for c, d in self.v["categories"].items()}
        self._card_cost = self._build_card_cost()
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

    def cid(self, cat: str, name: str) -> int:
        return self._idx[cat].get(name, 1)  # 1 = <UNK>

    def card_id(self, full: str) -> int:
        # "CARD.STRIKE_DEFECT" -> "STRIKE_DEFECT" -> 数字 id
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
        row[SeatCol.POTION_SLOTS] = 2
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

    def expanded_candidates(self, point: dict) -> list:
        """普通事件：从本地化补全该页全部可用选项（排除 LOCKED）。"""
        cands = point["candidates"]
        if point["kind"] == "event" and len(cands) == 1 and ".options." in cands[0]["id"]:
            key = cands[0]["id"]
            prefix = key.rsplit(".options.", 1)[0] + ".options."
            opts = [k for k in self.events_tbl
                    if k.startswith(prefix) and k.endswith(".title") and "LOCKED" not in k]
            if len(opts) > 1:
                return [{"id": k, "table": "events", "chosen": (k == key)} for k in opts]
        return cands

    def build(self, point: dict) -> list:
        """point: run_reconstruct 的一个决策点。返回 16 个基础表（None=空）。"""
        ctx = point["ctx"]
        character = point.get("character", "DEFECT")
        tables = [None] * 16

        # SEATS
        tables[Table.SEATS] = [self._seat_row(ctx, character)]

        # CARDS: 卡组（多集）
        deck = Counter(ctx["deck"])
        card_rows = []
        for name, cnt in sorted(deck.items()):
            base = name.rstrip("+")
            card_rows.append(self._card_row(Zone.DECK, -1, cnt, self.card_id(base), upgrade=len(name) - len(base)))

        # RELICS / POTIONS（已拥有）
        relic_rows = [
            [0, ItemZone.OWNED, i, self.card_id(r), -1, 2, 0, -1, 0]
            for i, r in enumerate(ctx["relics"])
        ]
        potion_rows = [
            [0, ItemZone.OWNED, i, self.card_id(p), 2, -1, 0]
            for i, p in enumerate(ctx["potions"])
        ]

        if point["kind"] == "card_reward":
            offer_start = len(card_rows)
            for i, c in enumerate(point["candidates"]):
                card_rows.append(self._card_row(Zone.OFFER, i, 1, self.card_id(c["id"])))

            opt = [0] * N_COLS[Table.OPTIONS]
            opt[OptionCol.KIND] = OptionKind.CARD_REWARD_ALT
            opt[OptionCol.KEY_ID] = 4
            opt[OptionCol.PRICE] = -1
            opt[OptionCol.AMOUNT] = -1
            opt[OptionCol.REF_TABLE] = -1
            opt[OptionCol.REF_ROW] = -1
            opt[OptionCol.GROUP] = -1
            opt[OptionCol.VAR_OFF] = -1
            opt[OptionCol.REF_OFF] = -1
            tables[Table.OPTIONS] = [opt]

            acts = [[Verb.CHOOSE_OPTION, 0, Table.OPTIONS, 0, -1, 0, 0]]
            for i in range(len(point["candidates"])):
                acts.append([Verb.PICK_OFFER_CARD, 0, Table.CARDS, offer_start + i, -1, 0, 0])
            tables[Table.ACTIONS] = acts
        else:  # event
            cands = self.expanded_candidates(point)
            option_rows = []
            action_rows = []
            for i, c in enumerate(cands):
                opt = [0] * N_COLS[Table.OPTIONS]
                opt[OptionCol.KIND] = OptionKind.EVENT_OPTION
                opt[OptionCol.POS] = i
                opt[OptionCol.KEY_ID] = 0
                opt[OptionCol.PRICE] = -1
                opt[OptionCol.AMOUNT] = -1
                opt[OptionCol.REF_TABLE] = -1
                opt[OptionCol.REF_ROW] = -1
                opt[OptionCol.GROUP] = -1
                opt[OptionCol.VAR_OFF] = -1
                opt[OptionCol.REF_OFF] = -1
                t = c.get("table")
                if t == "relics":
                    rid = self.cid("relic", c["id"])
                    idx = len(relic_rows)
                    relic_rows.append([0, ItemZone.OFFER, idx, rid, -1, 2, 0, -1, 0])
                    opt[OptionCol.REF_TABLE] = Table.RELICS
                    opt[OptionCol.REF_ROW] = idx
                elif t == "cards":
                    cid2 = self.cid("card", c["id"])
                    idx = len(card_rows)
                    card_rows.append(self._card_row(Zone.OFFER, idx, 1, cid2))
                    opt[OptionCol.REF_TABLE] = Table.CARDS
                    opt[OptionCol.REF_ROW] = idx
                option_rows.append(opt)
                action_rows.append([Verb.CHOOSE_OPTION, 0, Table.OPTIONS, i, -1, 0, 0])
            tables[Table.OPTIONS] = option_rows
            tables[Table.ACTIONS] = action_rows

        tables[Table.CARDS] = card_rows
        tables[Table.RELICS] = relic_rows
        tables[Table.POTIONS] = potion_rows
        return tables


def build_decision_frame(point, st: StateToTables, vocab_hash, catalog_hash, step_id=0) -> bytes:
    tables = st.build(point)
    g = [0] * 64
    g[G.KIND] = Kind.CARD_REWARD if point["kind"] == "card_reward" else Kind.EVENT
    g[G.ASCENSION] = int(point.get("ascension", 0))
    g[G.ACT_INDEX] = int(point.get("act", 0))
    g[G.ACT_FLOOR] = int(point.get("floor", 0))
    g[G.TOTAL_FLOOR] = int(point.get("floor", 0))
    return build_frame(g, tables, vocab_hash=vocab_hash, catalog_hash=catalog_hash, episode_id=1, step_id=step_id)


if __name__ == "__main__":
    # 自测：对第一个 .run 的第一个抓牌决策构建 frame
    files = config.find_run_files()
    if not files:
        raise SystemExit("未找到 .run 存档")
    run = json.loads(files[0].read_text(encoding="utf-8"))
    rec = RunReconstructor(run)
    points = [p for p in rec.reconstruct() if p["kind"] == "card_reward"]
    print(f"文件 {files[0].name}：{len(points)} 个抓牌决策点")
    st = StateToTables(config.vocab_dir())
    frame = build_decision_frame(points[0], st, vocab_hash=0x82D83FD5, catalog_hash=0x94BE17D6)
    print(f"第一个决策点 frame 编码完成：{len(frame)} 字节")
