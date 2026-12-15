#!/usr/bin/env python3
"""run_reconstruct: 从 Slay the Spire 2 的 .run 存档重建每层状态 + 决策点。

只依赖 .run 自身的事件日志（cards_gained/removed/transformed、potion_*、relic_*、
current_hp/current_gold 等），不依赖模拟器。旧版本近似：状态可精确重建（卡片 ID 稳定），
地图/VARS 留待后续（frame 编码时近似或置空）。

用法（测试）：
    ~/.spireadvisor/venv/bin/python run_reconstruct.py <某.run 文件>
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any


def _remove_card(deck: Counter, cid: str) -> None:
    """移除一张指定 id 的卡（优先移除未升级的那份）。"""
    levels = sorted(L for (c, L) in deck if c == cid and deck[(c, L)] > 0)
    if levels:
        deck[(cid, levels[0])] -= 1
        if deck[(cid, levels[0])] <= 0:
            del deck[(cid, levels[0])]


def _upgrade_card(deck: Counter, cid: str) -> None:
    """把一张指定 id 的卡升一级。"""
    levels = sorted(L for (c, L) in deck if c == cid and deck[(c, L)] > 0)
    if levels:
        L = levels[0]
        deck[(cid, L)] -= 1
        if deck[(cid, L)] <= 0:
            del deck[(cid, L)]
        deck[(cid, L + 1)] += 1


def _deck_to_list(deck: Counter) -> list[str]:
    out = []
    for (cid, up), cnt in deck.items():
        s = cid + ("+" * up) if up else cid
        out.extend([s] * cnt)
    return out


class RunReconstructor:
    """向前回放 .run 事件日志，重建每个决策点（抓牌/事件）的上下文快照。"""

    def __init__(self, run: dict[str, Any]):
        self.run = run
        self.character: str = run["players"][0].get("character", "?")
        self.ascension: int = int(run.get("ascension", 0))
        self.seed: str = run.get("seed", "")
        self.build_id: str = run.get("build_id", "")
        self.win: bool = bool(run.get("win", False))

    # ---- 基础状态 ----
    def _base_deck(self) -> Counter:
        deck = Counter()
        base_floor = self._base_floor()
        for c in self.run["players"][0]["deck"]:
            if int(c.get("floor_added_to_deck", 0)) <= base_floor:
                deck[(c["id"], int(c.get("current_upgrade_level", 0)))] += 1
        return deck

    def _base_floor(self) -> int:
        fl = [int(c.get("floor_added_to_deck", 1)) for c in self.run["players"][0]["deck"]]
        return min(fl) if fl else 1

    def _base_relics(self) -> list[str]:
        relics = []
        base_floor = self._base_floor()
        for r in self.run["players"][0]["relics"]:
            if int(r.get("floor_added_to_deck", 0)) <= base_floor:
                relics.append(r["id"])
        return relics

    # ---- 决策点识别 ----
    def _decision_kind(self, room: dict, ps: dict) -> str | None:
        if ps.get("card_choices"):
            return "card_reward"
        if ps.get("ancient_choice") or ps.get("event_choices"):
            return "event"
        return None

    def _candidates(self, kind: str, ps: dict) -> tuple[list[dict], str | None]:
        """返回 (候选列表, 玩家选择 id)。"""
        if kind == "card_reward":
            cands = []
            pick = None
            for cc in ps.get("card_choices", []):
                cid = cc.get("card", {}).get("id", "?")
                chosen = bool(cc.get("was_picked"))
                cands.append({"id": cid, "chosen": chosen})
                if chosen:
                    pick = cid
            if pick is None:
                pick = "SKIP"  # 玩家跳过（全部 was_picked=false）
            return cands, pick

        # 事件 1：先古之民（ancient_choice，有全部选项 + was_chosen）
        ancient = ps.get("ancient_choice", [])
        if ancient:
            cands = []
            pick = None
            for ac in ancient:
                key = ac.get("TextKey") or ac.get("title", {}).get("key", "?")
                table = ac.get("title", {}).get("table")
                chosen = bool(ac.get("was_chosen"))
                cands.append({"id": key, "table": table, "chosen": chosen})
                if chosen:
                    pick = key
            return cands, pick

        # 事件 2：普通事件（event_choices 只记录"选了什么"，无其它选项）
        cands = []
        pick = None
        for ec in ps.get("event_choices", []):
            key = ec.get("title", {}).get("key", "?")
            table = ec.get("title", {}).get("table")
            cands.append({"id": key, "table": table, "chosen": True})
            pick = key
            break
        return cands, pick

    # ---- 主回放 ----
    def reconstruct(self) -> list[dict]:
        deck = self._base_deck()
        relics = self._base_relics()
        potions: list[str] = []
        out: list[dict] = []
        floor = 0

        for act_idx, act in enumerate(self.run["map_point_history"]):
            for room in act:
                floor += 1
                ps_list = room.get("player_stats", [{}])
                if not ps_list:
                    continue
                ps = ps_list[0]

                # 应用卡牌增量
                for c in ps.get("cards_gained", []):
                    deck[(c["id"], 0)] += 1
                for c in ps.get("cards_removed", []):
                    _remove_card(deck, c["id"])
                for t in ps.get("cards_transformed", []):
                    _remove_card(deck, t["original_card"]["id"])
                    deck[(t["final_card"]["id"], 0)] += 1
                for cid in ps.get("upgraded_cards", []):
                    _upgrade_card(deck, cid)
                # 遗物
                for rc in ps.get("relic_choices", []):
                    if rc.get("was_picked"):
                        relics.append(rc["choice"])
                for r in ps.get("bought_relics", []):
                    relics.append(r)
                # 药水
                for pc in ps.get("potion_choices", []):
                    if pc.get("was_picked"):
                        potions.append(pc["choice"])
                for p in ps.get("potion_used", []):
                    if p in potions:
                        potions.remove(p)
                for p in ps.get("potion_discarded", []):
                    if p in potions:
                        potions.remove(p)

                kind = self._decision_kind(room, ps)
                if kind is None:
                    continue

                cands, pick = self._candidates(kind, ps)
                out.append({
                    "floor": floor,
                    "act": act_idx,
                    "kind": kind,
                    "node_model_id": (room.get("rooms") or [{}])[0].get("model_id"),
                    "candidates": cands,
                    "player_pick": pick,
                    "ctx": {
                        "hp": ps.get("current_hp"),
                        "max_hp": ps.get("max_hp"),
                        "gold": ps.get("current_gold"),
                        "deck": sorted(_deck_to_list(deck)),
                        "relics": list(relics),
                        "potions": list(potions),
                    },
                })
        return out


def main() -> int:
    path = Path(sys.argv[1])
    run = json.loads(path.read_text(encoding="utf-8"))
    rec = RunReconstructor(run)
    points = rec.reconstruct()
    print(f"文件: {path.name}")
    print(f"build_id={rec.build_id}  character={rec.character}  ascension={rec.ascension}  win={rec.win}")
    print(f"决策点 {len(points)} 个：")
    for p in points:
        ctx = p["ctx"]
        deckn = len(ctx["deck"])
        cand = ", ".join(f"{c['id']}{'✓' if c['chosen'] else ''}" for c in p["candidates"])
        print(f"  #{p['floor']:>2} [{p['kind']:>11}] {p['node_model_id'] or '':<18} "
              f"hp={ctx['hp']}/{ctx['max_hp']} gold={ctx['gold']} deck={deckn} 遗物{len(ctx['relics'])} 药水{len(ctx['potions'])}")
        print(f"        候选: {cand}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
