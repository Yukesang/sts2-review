#!/usr/bin/env python3
"""run_reconstruct: 从 Slay the Spire 2 的 .run 存档重建每层状态 + 决策点。

只依赖 .run 自身的事件日志（cards_gained/removed/transformed、potion_*、relic_*、
current_hp/current_gold 等），不依赖模拟器。旧版本近似：状态可精确重建（卡片 ID 稳定），
地图/VARS 留待后续（frame 编码时近似或置空）。

决策类型（kind）：
  card_reward   抓牌/选牌（战斗奖励、事件选牌、开局选牌）
  event         普通事件（event_choices，含分页 .options.）
  relic_choice  选遗物（开局 ancient_choice、宝箱/精英/首领/事件的 relic_choices>1）
  potion_choice 选药水（战斗奖励、开局、事件）
  rest_site     休息站（回血/锻造/冥想等）
  shop          商店（买牌/买遗物/买药水/删牌，多选）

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


def _downgrade_card(deck: Counter, cid: str) -> None:
    """把一张指定 id 的卡降一级（不低于 0）。"""
    levels = sorted(L for (c, L) in deck if c == cid and deck[(c, L)] > 0)
    if not levels:
        return
    L = levels[0]
    deck[(cid, L)] -= 1
    if deck[(cid, L)] <= 0:
        del deck[(cid, L)]
    deck[(cid, max(0, L - 1))] += 1


def _deck_to_list(deck: Counter) -> list[str]:
    out = []
    for (cid, up), cnt in deck.items():
        s = cid + ("+" * up) if up else cid
        out.extend([s] * cnt)
    return out


class RunReconstructor:
    """向前回放 .run 事件日志，重建每个决策点（抓牌/事件/遗物/药水/休息/商店）的上下文快照。"""

    def __init__(self, run: dict[str, Any]):
        self.run = run
        self.character: str = run["players"][0].get("character", "?")
        self.ascension: int = int(run.get("ascension", 0))
        self.seed: str = run.get("seed", "")
        self.build_id: str = run.get("build_id", "")
        self.win: bool = bool(run.get("win", False))
        self._rooms = self._flatten_rooms()

    # ---- 房间平铺 ----
    def _flatten_rooms(self) -> list[dict]:
        rooms: list[dict] = []
        floor = 0
        for act_idx, act in enumerate(self.run["map_point_history"]):
            for room in act:
                floor += 1
                rooms.append({
                    "floor": floor,
                    "act": act_idx,
                    "ps": (room.get("player_stats") or [{}])[0],
                    "mt": room.get("map_point_type", "?"),
                    "mid": (room.get("rooms") or [{}])[0].get("model_id"),
                })
        return rooms

    # ---- 基础状态（开局，未受第一个房间效果影响）----
    def _base_floor(self) -> int:
        fl = [int(c.get("floor_added_to_deck", 1)) for c in self.run["players"][0]["deck"]]
        return min(fl) if fl else 1

    def _first_ps(self) -> dict:
        return self._rooms[0]["ps"] if self._rooms else {}

    def _base_deck(self) -> Counter:
        """基础卡组 = floor <= base_floor 的卡，排除第一个房间（Neow）会回放重加的卡。"""
        deck: Counter = Counter()
        base_floor = self._base_floor()
        ps0 = self._first_ps()
        excl: set[str] = set()
        for c in ps0.get("cards_gained", []):
            excl.add(c["id"])
        for t in ps0.get("cards_transformed", []):
            excl.add(t["final_card"]["id"])
        for c in self.run["players"][0]["deck"]:
            if int(c.get("floor_added_to_deck", 0)) <= base_floor and c["id"] not in excl:
                deck[(c["id"], 0)] += 1  # 基础卡组一律未升级（升级在回放中应用）
        return deck

    def _base_relics(self) -> list[str]:
        relics: list[str] = []
        base_floor = self._base_floor()
        ps0 = self._first_ps()
        excl: set[str] = set()
        for rc in ps0.get("relic_choices", []):
            if rc.get("was_picked"):
                excl.add(rc["choice"])
        for r in ps0.get("bought_relics", []):
            excl.add(r)
        for r in self.run["players"][0]["relics"]:
            if int(r.get("floor_added_to_deck", 0)) <= base_floor and r["id"] not in excl:
                relics.append(r["id"])
        return relics

    # ---- 决策识别 ----
    def _decisions(self, ps: dict, mt: str) -> list[dict]:
        """返回该房间的所有决策点（每个 = {kind, candidates, pick}）。"""
        out: list[dict] = []
        if mt == "shop":
            d = self._shop_decision(ps)
            if d:
                out.append(d)
            return out
        # 先古事件（NEOW/OROBAS/VAKUU）：ancient_choice 永远是「选 1/3 遗物」
        if ps.get("ancient_choice"):
            out.append(self._ancient_decision(ps))
            # 此时 event_choices / relic_choices 是同一选择的冗余记录，跳过
        else:
            if ps.get("event_choices"):
                d = self._event_decision(ps)
                if d:
                    out.append(d)
            rc = ps.get("relic_choices", [])
            if len(rc) > 1:
                out.append(self._relic_decision(ps))
        if ps.get("card_choices"):
            out.append(self._card_decision(ps))
        if ps.get("potion_choices"):
            out.append(self._potion_decision(ps))
        if ps.get("rest_site_choices"):
            out.append(self._rest_decision(ps))
        return out

    def _card_decision(self, ps: dict) -> dict:
        cands: list[dict] = []
        pick = None
        for cc in ps.get("card_choices", []):
            cid = cc.get("card", {}).get("id", "?")
            chosen = bool(cc.get("was_picked"))
            cands.append({"id": cid, "table": "cards", "chosen": chosen})
            if chosen:
                pick = cid
        if pick is None:
            pick = "SKIP"
        return {"kind": "card_reward", "candidates": cands, "pick": pick}

    def _ancient_decision(self, ps: dict) -> dict:
        cands: list[dict] = []
        pick = None
        for ac in ps.get("ancient_choice", []):
            key = ac.get("TextKey") or ac.get("title", {}).get("key", "?")
            table = ac.get("title", {}).get("table") or "relics"
            chosen = bool(ac.get("was_chosen"))
            cands.append({"id": key, "table": table, "chosen": chosen})
            if chosen:
                pick = key
        return {"kind": "relic_choice", "candidates": cands, "pick": pick}

    def _relic_decision(self, ps: dict) -> dict:
        cands: list[dict] = []
        pick = None
        for rc in ps.get("relic_choices", []):
            rid = rc.get("choice", "?")
            chosen = bool(rc.get("was_picked"))
            cands.append({"id": rid, "table": "relics", "chosen": chosen})
            if chosen:
                pick = rid
        return {"kind": "relic_choice", "candidates": cands, "pick": pick}

    def _potion_decision(self, ps: dict) -> dict:
        cands: list[dict] = []
        pick = None
        for pc in ps.get("potion_choices", []):
            pid = pc.get("choice", "?")
            chosen = bool(pc.get("was_picked"))
            cands.append({"id": pid, "table": "potions", "chosen": chosen})
            if chosen:
                pick = pid
        if pick is None:
            pick = "SKIP"
        return {"kind": "potion_choice", "candidates": cands, "pick": pick}

    def _rest_decision(self, ps: dict) -> dict:
        chosen = list(ps.get("rest_site_choices", []))
        base = ["HEAL", "SMITH"]
        # MEND 是联机「治疗其他玩家」动作，单人局模型无法编码（target != seat 断言），排除
        extra = [c for c in chosen if c not in base and c != "MEND"]
        opts = list(dict.fromkeys(base + extra))
        cands = [{"id": o, "table": "rest", "chosen": (o in chosen)} for o in opts]
        pick = next((c for c in chosen if c in opts), None)
        return {"kind": "rest_site", "candidates": cands, "pick": pick}

    def _event_decision(self, ps: dict) -> dict | None:
        cands: list[dict] = []
        pick = None
        for ec in ps.get("event_choices", []):
            key = ec.get("title", {}).get("key", "?")
            table = ec.get("title", {}).get("table")
            cands.append({"id": key, "table": table, "chosen": True})
            pick = key
            break  # 普通事件只记录「选了什么」；分页选项在编码层补全
        if not cands:
            return None
        return {"kind": "event", "candidates": cands, "pick": pick}

    def _shop_decision(self, ps: dict) -> dict | None:
        cands: list[dict] = []
        for cc in ps.get("card_choices", []):
            cid = cc.get("card", {}).get("id", "?")
            cands.append({"id": cid, "section": "card", "chosen": bool(cc.get("was_picked"))})
        for rc in ps.get("relic_choices", []):
            cands.append({"id": rc.get("choice", "?"), "section": "relic", "chosen": bool(rc.get("was_picked"))})
        for pc in ps.get("potion_choices", []):
            cands.append({"id": pc.get("choice", "?"), "section": "potion", "chosen": bool(pc.get("was_picked"))})
        for cr in ps.get("cards_removed", []):
            cands.append({"id": cr["id"], "section": "removal", "chosen": True})
        if not cands:
            return None
        pick = [c["id"] for c in cands if c["chosen"]]
        return {"kind": "shop", "candidates": cands, "pick": pick}

    # ---- 状态推进 ----
    def _apply_effects(self, deck: Counter, relics: list[str], potions: list[str], ps: dict) -> None:
        # 移除 / 变换（先处理：变换会先移除原卡）
        for c in ps.get("cards_removed", []):
            _remove_card(deck, c["id"])
        for t in ps.get("cards_transformed", []):
            _remove_card(deck, t["original_card"]["id"])
            deck[(t["final_card"]["id"], 0)] += 1
        # 降级 / 升级
        for cid in ps.get("downgraded_cards", []):
            _downgrade_card(deck, cid)
        for cid in ps.get("upgraded_cards", []):
            _upgrade_card(deck, cid)
        # 获得卡（含无色）
        for c in ps.get("cards_gained", []):
            deck[(c["id"], 0)] += 1
        for c in ps.get("bought_colorless", []):
            deck[(c, 0)] += 1
        # 遗物
        for rc in ps.get("relic_choices", []):
            if rc.get("was_picked"):
                relics.append(rc["choice"])
        for r in ps.get("bought_relics", []):
            relics.append(r)
        for r in ps.get("relics_removed", []):
            if r in relics:
                relics.remove(r)
        # 药水
        for pc in ps.get("potion_choices", []):
            if pc.get("was_picked"):
                potions.append(pc["choice"])
        for p in ps.get("bought_potions", []):
            potions.append(p)
        for p in ps.get("potion_used", []):
            if p in potions:
                potions.remove(p)
        for p in ps.get("potion_discarded", []):
            if p in potions:
                potions.remove(p)

    # ---- 主回放 ----
    def reconstruct(self) -> list[dict]:
        deck = self._base_deck()
        relics = self._base_relics()
        potions: list[str] = []
        out: list[dict] = []

        for room in self._rooms:
            ps = room["ps"]
            mt = room["mt"]
            gold = int(ps.get("current_gold") or 0)
            if mt == "shop":
                # 商店决策发生在花钱之前，还原进入商店时的金币
                gold += int(ps.get("gold_spent") or 0)
            ctx = {
                "hp": ps.get("current_hp"),
                "max_hp": ps.get("max_hp"),
                "gold": gold,
                "deck": sorted(_deck_to_list(deck)),
                "relics": list(relics),
                "potions": list(potions),
            }
            for d in self._decisions(ps, mt):
                out.append({
                    "floor": room["floor"],
                    "act": room["act"],
                    "kind": d["kind"],
                    "node_model_id": room["mid"],
                    "candidates": d["candidates"],
                    "player_pick": d["pick"],
                    "ctx": ctx,
                })
            self._apply_effects(deck, relics, potions, ps)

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
        pick = p["player_pick"]
        if isinstance(pick, list):
            pick = "[" + ",".join(pick) + "]"
        print(f"  #{p['floor']:>2} [{p['kind']:>13}] {p['node_model_id'] or '':<18} "
              f"hp={ctx['hp']}/{ctx['max_hp']} gold={ctx['gold']} deck={deckn} 遗物{len(ctx['relics'])} 药水{len(ctx['potions'])}")
        print(f"        选={pick}  候选: {cand}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
