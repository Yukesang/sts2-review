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

from .event_quirks import quirks_for


def _remove_card(deck: Counter, cid: str, upgrade: int | None = None) -> None:
    """移除一张指定 id 的卡；给了 upgrade 就优先移除该升级等级，否则优先未升级。"""
    levels = sorted(L for (c, L) in deck if c == cid and deck[(c, L)] > 0)
    if upgrade is not None and (cid, int(upgrade)) in deck and deck[(cid, int(upgrade))] > 0:
        levels = [int(upgrade)]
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


# 「自动升级」遗物：拾起即随机升级、不弹选牌屏。其触发的 upgraded_cards 是被动结算，
# 不是玩家的选牌决策（对比 POMANDER「升级一张」= 手动选牌，要保留决策）。
# 新增同类遗物只需在这里加一个名字。
AUTO_UPGRADE_RELICS = frozenset({"WAR_PAINT", "WHETSTONE", "SAND_CASTLE", "YUMMY_COOKIE"})


class RunReconstructor:
    """向前回放 .run 事件日志，重建每个决策点（抓牌/事件/遗物/药水/休息/商店）的上下文快照。"""

    def __init__(self, run: dict[str, Any], *, max_upgrade=None, removable=None):
        self.run = run
        self.character: str = run["players"][0].get("character", "?")
        self.ascension: int = int(run.get("ascension", 0))
        self.seed: str = run.get("seed", "")
        self.build_id: str = run.get("build_id", "")
        self.win: bool = bool(run.get("win", False))
        self.potion_slots: int = int(run["players"][0].get("max_potion_slot_count") or 3)
        self._max_upgrade = max_upgrade  # callable(cid_str)->int；None=不过滤（候选含已满级牌）
        self._removable = removable or (lambda cid: True)  # callable(cid_str)->bool；False=不可移除（Eternal）
        self._rooms = self._flatten_rooms()

    # ---- 房间平铺 ----
    def _flatten_rooms(self) -> list[dict]:
        rooms: list[dict] = []
        floor = 0
        for act_idx, act in enumerate(self.run["map_point_history"]):
            for room in act:
                floor += 1
                rooms0 = (room.get("rooms") or [{}])[0]
                # room_type 是权威房间类型；map_point_type 对「?」节点恒记 "unknown"，
                # 会掩盖掉真正的战斗 / 宝箱 / 商店。「?」事件与先古事件统一归并为 event。
                mt = rooms0.get("room_type") or room.get("map_point_type", "?")
                if mt == "event":
                    mt = "unknown"
                rooms.append({
                    "floor": floor,
                    "act": act_idx,
                    "ps": (room.get("player_stats") or [{}])[0],
                    "mt": mt,
                    "mid": rooms0.get("model_id"),
                })
        return rooms

    # ---- 基础状态（开局，未受第一个房间效果影响）----
    def _base_floor(self) -> int:
        fl = [int(c.get("floor_added_to_deck", 1)) for c in self.run["players"][0]["deck"]]
        return min(fl) if fl else 1

    def _first_ps(self) -> dict:
        return self._rooms[0]["ps"] if self._rooms else {}

    def _base_deck(self) -> Counter:
        """基础卡组 = floor <= base_floor 的牌，排除第一个房间（Neow）会回放重加的卡。

        从「最终 deck」读 floor<=base_floor 的牌，再反向回放所有房间的
        cards_transformed(original) / cards_removed，把「floor<=base_floor 但后来
        被移除/变换掉」的基础牌加回（它们已不在最终 deck 里）。
        """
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
        # 反向回放：加回被移除/变换掉的基础牌（original/removed 的 floor <= base_floor）
        for act in self.run["map_point_history"]:
            for room in act:
                psr = (room.get("player_stats") or [{}])[0]
                for t in psr.get("cards_transformed", []):
                    oc = t.get("original_card") or {}
                    if int(oc.get("floor_added_to_deck", 0)) <= base_floor:
                        deck[(oc["id"], 0)] += 1
                for r in psr.get("cards_removed", []):
                    if int(r.get("floor_added_to_deck", 0)) <= base_floor:
                        deck[(r["id"], 0)] += 1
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
    def _decisions(self, ps: dict, mt: str, deck: Counter) -> list[dict]:
        """返回该房间的所有决策点（每个 = {kind, candidates, pick}）。"""
        out: list[dict] = []
        if mt == "shop":
            d = self._shop_decision(ps)
            if d:
                out.append(d)
        else:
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
        # 第二屏「选牌」（休息站强化 / 商店删牌 / 事件·先古·宝箱 的升级·移除·变换）
        out.extend(self._card_select_decisions(ps, mt, deck))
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
        ecs = ps.get("event_choices", [])
        if not ecs:
            return None
        trail = [ec.get("title", {}).get("key", "?") for ec in ecs]
        first = ecs[0].get("title", {})
        pick = trail[0]
        # 候选仍是「第一页」（编码层补全整页选项）；多页时只评估第一屏，其余页仅记录轨迹
        cands = [{"id": pick, "table": first.get("table"), "chosen": True}]
        d = {"kind": "event", "candidates": cands, "pick": pick}
        if len(trail) > 1:
            d["event_trail"] = trail
        return d

    def _shop_decision(self, ps: dict) -> dict | None:
        cands: list[dict] = []
        for cc in ps.get("card_choices", []):
            cid = cc.get("card", {}).get("id", "?")
            cands.append({"id": cid, "section": "card", "chosen": bool(cc.get("was_picked"))})
        # 商店买的牌记在 cards_gained（买走后从货架移除、不在 card_choices），补上。
        for cg in ps.get("cards_gained", []):
            cid = cg.get("id") if isinstance(cg, dict) else cg
            cands.append({"id": cid, "section": "card", "chosen": True})
        for rc in ps.get("relic_choices", []):
            cands.append({"id": rc.get("choice", "?"), "section": "relic", "chosen": bool(rc.get("was_picked"))})
        for pc in ps.get("potion_choices", []):
            cands.append({"id": pc.get("choice", "?"), "section": "potion", "chosen": bool(pc.get("was_picked"))})
        # 删牌不并入商店多选：统一由 _card_select_decisions 生成独立的「移除」子决策
        # （候选为完整牌组 + 删牌规则），避免同一张牌在 shop 与 card_select 里重复记两次。
        if not cands:
            return None
        pick = [c["id"] for c in cands if c["chosen"]]
        return {"kind": "shop", "candidates": cands, "pick": pick}

    # ---- 第二屏「选牌」决策（CARD_SELECT）----
    def _upgradable(self, cid: str, up: int) -> bool:
        if self._max_upgrade is None:
            return True
        try:
            return up < int(self._max_upgrade(cid))
        except Exception:
            return True

    @staticmethod
    def _result_card_ids(results) -> list[str]:
        """结果字段 → 被操作的卡 id 列表（兼容 str / removed dict / transformed dict）。

        removed/transformed 条目若带 current_upgrade_level，id 追加 '+' 以区分升级等级，
        与 deck 的 (cid, upgrade) 候选分组对齐。
        """
        ids: list[str] = []
        for r in results or []:
            if isinstance(r, str):
                ids.append(r)
            elif isinstance(r, dict):
                oc = r.get("original_card")
                if isinstance(oc, dict) and oc.get("id"):
                    raw = oc  # transformed：选的是原卡
                elif r.get("id"):
                    raw = r    # removed：直接 id
                else:
                    continue
                up = int(raw.get("current_upgrade_level") or 0)
                ids.append(str(raw["id"]) + ("+" * up if up > 0 else ""))
        return [i for i in ids if i]

    @staticmethod
    def _has_passive_prop(r) -> bool:
        """结果条目是否带「被动机制标记」：props.ints 非空 = 游戏自动结算（非玩家选择）。

        已观察到的标记：藏宝图 SpoilsMap(SpoilsActIndex)、负罪 Guilty(CombatsSeen)、
        寻龙尺 Dowsing(RoomsEntered)。主动删牌/变换的条目不带 props，故不会误伤；
        未来新增被动机制，只要游戏照旧打 props 标记，就自动被这里覆盖。
        """
        if not isinstance(r, dict):
            return False
        p = r.get("props")
        return isinstance(p, dict) and bool(p.get("ints"))

    @staticmethod
    def _passive_upgrade(ps: dict) -> bool:
        """该房间的 upgraded_cards 是否由「自动升级遗物」被动触发（无选牌屏）。"""
        for rc in ps.get("relic_choices") or []:
            c = rc.get("choice", "")
            name = c.split(".", 1)[1] if c.startswith("RELIC.") else c
            if name in AUTO_UPGRADE_RELICS:
                return True
        return False

    def _card_select_decisions(self, ps: dict, mt: str, deck: Counter) -> list[dict]:
        """从「结果字段」反推第二屏选牌决策（仅房间白名单内），候选从决策前牌组派生。"""
        if mt not in ("rest_site", "shop", "unknown", "ancient", "treasure"):
            return []
        out: list[dict] = []

        def agg(filter_fn) -> dict[str, int]:
            d: dict[str, int] = {}
            for (cid, up), cnt in deck.items():
                if cnt > 0 and filter_fn(cid, up):
                    key = cid + ("+" * up if up > 0 else "")
                    d[key] = d.get(key, 0) + cnt
            return d

        def resolve_pick(pid: str, cand: dict[str, int]) -> str:
            if pid in cand:
                return pid
            # 结果字段（尤其 upgraded_cards）只记基础 id；若牌组里存在升级版本则匹配到同基础 id 的候选
            base = pid.rstrip("+")
            matches = [k for k in cand if k.rstrip("+") == base]
            if matches:
                # 结果不记升级等级时优先未升级/最低等级的那份
                return sorted(matches, key=lambda k: (len(k) - len(k.rstrip("+")), k))[0]
            return pid

        def make(sub: str, ids: list[str], cand: dict[str, int]) -> None:
            # 每个结果 id 生成一个独立决策（单选）；候选集合相同、pick 各不同
            for pid in ids:
                pid = resolve_pick(pid, cand)
                cands = [
                    {"id": cid, "table": "cards", "chosen": (cid == pid), "count": cnt}
                    for cid, cnt in sorted(cand.items())
                ]
                out.append({"kind": "card_select", "sub": sub, "candidates": cands, "pick": pid})

        # 「主动决策」过滤：结果字段里混着被动结算，这里只保留玩家主动选择的部分。
        # 1) 带 props 的移除/变换 = 被动（藏宝图/负罪/寻龙尺），剔除；
        # 2) 自动升级遗物触发的 upgraded = 被动，整房剔除；
        # 3) 自动移除事件（滑脚木桥「跨越」）= 随机移除、无选牌屏，剔除（见 event_quirks）。
        ups = [] if self._passive_upgrade(ps) else self._result_card_ids(ps.get("upgraded_cards"))
        if ups:
            make("upgrade", ups, agg(lambda cid, up: self._upgradable(cid, up)))
        rems = [] if quirks_for(ps).get("auto_remove") else self._result_card_ids(
            [r for r in (ps.get("cards_removed") or []) if not self._has_passive_prop(r)]
        )
        if rems:
            # 删牌候选要排除「不可移除」的牌（Eternal 关键词，如进阶之灾），否则规则/模型会误荐删它。
            make("removal", rems, agg(lambda cid, up: self._removable(cid)))
        trs = self._result_card_ids(
            [t for t in (ps.get("cards_transformed") or [])
             if not self._has_passive_prop(t.get("original_card") if isinstance(t, dict) else t)]
        )
        if trs:
            make("transform", trs, agg(lambda cid, up: True))
        return out

    # ---- 状态推进 ----
    def _apply_effects(self, deck: Counter, relics: list[str], potions: list[str], ps: dict) -> None:
        # 移除 / 变换（先处理：变换会先移除原卡）
        for c in ps.get("cards_removed", []):
            _remove_card(deck, c["id"], int(c.get("current_upgrade_level") or 0))
        for t in ps.get("cards_transformed", []):
            oc, fc = t["original_card"], t["final_card"]
            _remove_card(deck, oc["id"], int(oc.get("current_upgrade_level") or 0))
            deck[(fc["id"], int(fc.get("current_upgrade_level") or 0))] += 1
        # 降级 / 升级
        for cid in ps.get("downgraded_cards", []):
            _downgrade_card(deck, cid)
        for cid in ps.get("upgraded_cards", []):
            _upgrade_card(deck, cid)
        # 获得卡（含无色）
        for c in ps.get("cards_gained", []):
            deck[(c["id"], int(c.get("current_upgrade_level") or 0))] += 1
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
                "potion_slots": self.potion_slots,
            }
            for d in self._decisions(ps, mt, deck):
                rec = {
                    "floor": room["floor"],
                    "act": room["act"],
                    "kind": d["kind"],
                    "sub": d.get("sub"),
                    "node_model_id": room["mid"],
                    "candidates": d["candidates"],
                    "player_pick": d["pick"],
                    "ctx": ctx,
                }
                if d.get("event_trail"):
                    rec["event_trail"] = d["event_trail"]
                out.append(rec)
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
