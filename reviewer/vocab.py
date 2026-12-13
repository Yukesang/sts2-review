#!/usr/bin/env python3
"""review_dump: 从 OBS frame + infer 响应提取「复盘决策点」记录（schema v1）。

既可作为独立脚本测试（对单个 frame 文件），也可被 advisor_server 的 infer 钩子 import。
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from . import config  # noqa: F401
from spire.proto import Frame
from spire.schema import (
    G,
    Kind,
    Table,
    Verb,
    Zone,
    OptionKind,
    ActionCol,
    CardCol,
    SeatCol,
    RelicCol,
    PotionCol,
    OptionCol,
)

# 类别 -> localization 表名（复数）
LOC_TABLE = {
    "card": "cards",
    "relic": "relics",
    "potion": "potions",
    "event": "events",
    "character": "characters",
    "power": "powers",
    "enchantment": "enchantments",
    "monster": "monsters",
    "orb": "orbs",
    "affliction": "afflictions",
    "act": "acts",
}


@dataclass
class Vocab:
    """极简 vocab/catalog/localization 封装（仅做名字反查）。"""

    categories: dict[str, list[str]]
    loc_tables: dict[str, dict[str, str]]
    game_version: str | None = None

    @classmethod
    def load(cls, vocab_dir: Path) -> "Vocab":
        vocab_dir = Path(vocab_dir)
        v = json.loads((vocab_dir / "vocab.json").read_text(encoding="utf-8"))
        categories = {
            name: list(cat.get("entries", [])) for name, cat in v.get("categories", {}).items()
        }
        loc_tables: dict[str, dict[str, str]] = {}
        # 优先 zhs，其次 eng 兜底
        for fname in ("fair-localization-zhs.json", "fair-localization-eng.json"):
            p = vocab_dir / fname
            if not p.is_file():
                continue
            loc = json.loads(p.read_text(encoding="utf-8"))
            for k, v2 in loc.get("tables", {}).items():
                loc_tables.setdefault(k, dict(v2))
        game_version = cls._detect_game_version(vocab_dir)
        return cls(categories=categories, loc_tables=loc_tables, game_version=game_version)

    @staticmethod
    def _detect_game_version(vocab_dir: Path) -> str | None:
        # 1) 游戏 release_info.json（权威）：从 vocab 目录向上找 Contents/Resources/release_info.json
        p = vocab_dir
        for _ in range(7):
            for cand in (p / "Contents" / "Resources" / "release_info.json", p / "release_info.json"):
                if cand.is_file():
                    try:
                        info = json.loads(cand.read_text(encoding="utf-8"))
                        v = info.get("version")
                        if v:
                            return str(v)
                    except Exception:
                        pass
            p = p.parent
        # 2) catalog.json 的 game_version（词表基线，兜底）
        try:
            cat = json.loads((vocab_dir / "catalog.json").read_text(encoding="utf-8"))
            if cat.get("game_version"):
                return str(cat["game_version"])
        except Exception:
            pass
        return None

    def identifier(self, cat: str, idx: int) -> str:
        entries = self.categories.get(cat, [])
        if 0 <= idx < len(entries):
            return entries[idx]
        return f"<UNK:{idx}>"

    def name(self, cat: str, idx: int) -> str:
        """返回显示名（zhs 优先，eng 兜底，最后退回标识符）。"""
        ident = self.identifier(cat, idx)
        if ident.startswith("<") or ident in ("<PAD>", "<UNK>"):
            return ident
        tables = [LOC_TABLE.get(cat, cat)]
        if cat == "event":
            tables.append("ancients")  # 事件名（如 NEOW）在 ancients 表
        for t in tables:
            table = self.loc_tables.get(t, {})
            title = table.get(f"{ident}.title")
            if title:
                return title
        return ident


def _row_or_none(table, i):
    if table is None or i < 0 or i >= table.shape[0]:
        return None
    return table[i]


class RecordBuilder:
    """从一个已解析 frame + infer 响应构建决策点记录。"""

    def __init__(self, vocab: Vocab):
        self.vocab = vocab

    def _kind(self, g) -> str | None:
        k = int(g[G.KIND])
        return {Kind.CARD_REWARD: "card_reward", Kind.EVENT: "event"}.get(k)

    def _ctx(self, frame: Frame) -> dict[str, Any]:
        g = frame.gvals
        seats = frame.tables[Table.SEATS]
        seat0 = _row_or_none(seats, 0)
        hp = max_hp = gold = None
        char = None
        if seat0 is not None:
            hp = int(seat0[SeatCol.HP])
            max_hp = int(seat0[SeatCol.MAX_HP])
            gold = int(seat0[SeatCol.GOLD])
            char = self.vocab.name("character", int(seat0[SeatCol.CHARACTER_ID]))

        cards = frame.tables[Table.CARDS]
        deck: list[str] = []
        if cards is not None:
            for row in cards:
                if int(row[CardCol.ZONE]) == Zone.DECK:
                    name = self.vocab.name("card", int(row[CardCol.CARD_ID]))
                    count = max(1, int(row[CardCol.COUNT]))
                    deck.extend([name] * count)

        relics = frame.tables[Table.RELICS]
        relic_names: list[str] = []
        if relics is not None:
            for row in relics:
                relic_names.append(self.vocab.name("relic", int(row[RelicCol.RELIC_ID])))

        potions = frame.tables[Table.POTIONS]
        potion_names: list[str] = []
        if potions is not None:
            for row in potions:
                potion_names.append(self.vocab.name("potion", int(row[PotionCol.POTION_ID])))

        return {
            "character": char,
            "hp": hp,
            "max_hp": max_hp,
            "gold": gold,
            "deck": deck,
            "relics": relic_names,
            "potions": potion_names,
            "ascension": int(g[G.ASCENSION]),
        }

    def _candidate(self, frame: Frame, i: int) -> dict[str, Any]:
        """返回候选的 {id, label, kind}。"""
        acts = frame.tables[Table.ACTIONS]
        row = _row_or_none(acts, i)
        verb = int(row[ActionCol.VERB])
        src_table = int(row[ActionCol.SRC_TABLE])
        src_row = int(row[ActionCol.SRC_ROW])

        if verb == Verb.PICK_OFFER_CARD:
            card_row = _row_or_none(frame.tables[Table.CARDS], src_row)
            cid = int(card_row[CardCol.CARD_ID]) if card_row is not None else -1
            name = self.vocab.name("card", cid)
            return {"id": f"CARD.{name}", "label": name}

        if verb == Verb.CHOOSE_OPTION:
            opt_row = _row_or_none(frame.tables[Table.OPTIONS], src_row)
            if opt_row is not None and int(opt_row[OptionCol.KIND]) == OptionKind.CARD_REWARD_ALT:
                return {"id": "SKIP", "label": "Skip"}
            # 事件选项：优先解析其引用的实体（遗物/卡牌）
            if opt_row is not None:
                ref_table = int(opt_row[OptionCol.REF_TABLE])
                ref_row = int(opt_row[OptionCol.REF_ROW])
                if ref_table == Table.RELICS:
                    relic_row = _row_or_none(frame.tables[Table.RELICS], ref_row)
                    rid = int(relic_row[RelicCol.RELIC_ID]) if relic_row is not None else -1
                    name = self.vocab.name("relic", rid)
                    return {"id": f"RELIC.{name}", "label": name}
                if ref_table == Table.CARDS:
                    card_row = _row_or_none(frame.tables[Table.CARDS], ref_row)
                    cid = int(card_row[CardCol.CARD_ID]) if card_row is not None else -1
                    name = self.vocab.name("card", cid)
                    return {"id": f"CARD.{name}", "label": name}
            return {"id": f"OPTION.{i}", "label": f"Option {i + 1}"}

        return {"id": f"ACTION.{i}", "label": f"Action {i + 1} (verb={verb})"}

    def build(
        self,
        frame: Frame,
        resp: Mapping[str, Any],
        *,
        run_id: str,
        seq: int,
    ) -> dict[str, Any] | None:
        g = frame.gvals
        kind = self._kind(g)
        if kind is None:
            return None  # 只录抓牌 + 事件

        actions = resp.get("actions", [])
        candidates: list[dict[str, Any]] = []
        by_row: dict[int, dict[str, Any]] = {}
        for a in actions:
            row = int(a["row"])
            base = self._candidate(frame, row)
            entry = {
                "row": row,
                "id": base["id"],
                "label": base["label"],
                "logit": float(a.get("logit", 0.0)),
                "prob": float(a.get("prob", 0.0)),
                "delta_logit": float(a.get("delta_logit", 0.0)),
                "banned": bool(a.get("banned", False)),
            }
            candidates.append(entry)
            by_row[row] = entry

        # AI 首选 = policy argmax（resp 已按 banned/prob 降序，第一个非 banned 即首选）
        ai_pick = next((c for c in candidates if not c["banned"]), candidates[0])

        event_id = int(g[G.EVENT_ID])
        node_model_id = self.vocab.name("event", event_id) if kind == "event" and event_id else None

        rec = {
            "type": "decision",
            "run_id": run_id,
            "schema_version": 1,
            "source": "live-dump",
            "context_quality": "full",
            "seq": seq,
            "floor": int(g[G.TOTAL_FLOOR]),
            "act": int(g[G.ACT_INDEX]),
            "decision_kind": kind,
            "node_model_id": node_model_id,
            "ctx": self._ctx(frame),
            "candidates": candidates,
            "ai_pick_id": ai_pick["id"],
            "ai_pick_metric": "policy",
            "state_pwin": float(resp.get("pwin", 0.0)),
            "state_value": float(resp.get("value", 0.0)),
            # 以下由「下一请求的 prev_action」回填
            "player_pick_id": None,
            "player_delta_logit": None,
        }
        return rec


def dump_record(rec: dict[str, Any]) -> str:
    return json.dumps(rec, ensure_ascii=False, separators=(",", ":"))


class ReviewRecorder:
    """在服务端每个 infer 调用处驱动：缓冲一条记录，用下一请求的 prev_action 回填玩家选择。"""

    def __init__(self, out_dir: Path, vocab: Vocab, *, enabled: bool = True):
        self.out_dir = Path(out_dir)
        self.vocab = vocab
        self.enabled = enabled
        self.builder = RecordBuilder(vocab)
        self._pending: dict[str, dict[str, Any]] = {}  # game -> pending record
        self._seq: dict[str, int] = {}  # game -> next seq
        self._meta_written: set[str] = set()
        self._seen: dict[str, set[tuple[int, int]]] = {}  # game -> {(episode_id, step_id)}

    def _reviews_dir(self) -> Path:
        d = self.out_dir / "reviews"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _write_run_meta(self, run_id: str, rec: dict[str, Any], resp: Mapping[str, Any], frame: Frame) -> None:
        if run_id in self._meta_written:
            return
        self._meta_written.add(run_id)
        meta = {
            "type": "run_meta",
            "run_id": run_id,
            "schema_version": 1,
            "character": rec["ctx"].get("character"),
            "ascension": rec["ctx"].get("ascension"),
            "model": resp.get("model"),
            "vocab_hash": f"0x{int(frame.vocab_hash) & 0xFFFFFFFF:08X}",
            "game_version": self.vocab.game_version,
            "source": "live-dump",
        }
        path = self._reviews_dir() / f"{run_id}.jsonl"
        path.write_text(dump_record(meta) + "\n", encoding="utf-8")
        # manifest
        manifest = {
            "run_id": run_id,
            "character": rec["ctx"].get("character"),
            "ascension": rec["ctx"].get("ascension"),
            "model": resp.get("model"),
            "vocab_hash": meta["vocab_hash"],
            "game_version": self.vocab.game_version,
            "source": "live-dump",
            "schema_version": 1,
            "file": f"reviews/{run_id}.jsonl",
        }
        with (self.out_dir / "runs.jsonl").open("a", encoding="utf-8") as f:
            f.write(dump_record(manifest) + "\n")

    def _append_decision(self, run_id: str, rec: dict[str, Any]) -> None:
        path = self._reviews_dir() / f"{run_id}.jsonl"
        with path.open("a", encoding="utf-8") as f:
            f.write(dump_record(rec) + "\n")

    def observe(
        self,
        game: str,
        frame: Frame,
        resp: Mapping[str, Any],
        prev_action: int,
        peek: bool,
    ) -> None:
        if not self.enabled or peek:
            return
        key = (int(frame.episode_id), int(frame.step_id))
        seen = self._seen.setdefault(game, set())
        if key in seen:
            return
        seen.add(key)
        # 1. 用本请求的 prev_action 回填上一条记录
        prev = self._pending.pop(game, None)
        if prev is not None:
            rec = prev["record"]
            cands = rec["candidates"]
            pick = next((c for c in cands if c["row"] == prev_action), None)
            if pick is not None:
                rec["player_pick_id"] = pick["id"]
                rec["player_delta_logit"] = pick["delta_logit"]
            self._write_run_meta(game, rec, prev["resp"], prev["frame"])
            self._append_decision(game, rec)
        # 2. 用当前 frame + resp 构建新记录
        seq = self._seq.get(game, 0) + 1
        rec = self.builder.build(frame, resp, run_id=game, seq=seq)
        if rec is not None:
            self._seq[game] = seq
            self._pending[game] = {"record": rec, "resp": resp, "frame": frame}

    def flush(self, game: str) -> None:
        """对局结束（reset / terminal）时把最后一条未回填的记录落盘。"""
        prev = self._pending.pop(game, None)
        if prev is not None:
            rec = prev["record"]
            self._write_run_meta(game, rec, prev["resp"], prev["frame"])
            self._append_decision(game, rec)


# --------------------------------------------------------------------------- 独立测试
def _test(frame_path: Path, vocab_dir: Path) -> None:
    from spire.proto import parse_frame

    vocab = Vocab.load(vocab_dir)
    builder = RecordBuilder(vocab)
    frame = parse_frame(frame_path.read_bytes())
    # 仅测提取部分：resp 用占位（真实分数需经 infer）
    resp = {
        "actions": [{"row": i, "prob": 0.0, "logit": 0.0, "delta_logit": 0.0, "banned": False}
                    for i in range(frame.n_actions)],
        "pwin": 0.0,
        "value": 0.0,
    }
    rec = builder.build(frame, resp, run_id="test", seq=1)
    print(json.dumps(rec, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _test(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) > 2 else Path(sys.argv[1]).parent)
