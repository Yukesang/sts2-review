#!/usr/bin/env python3
"""postprocess：对 data 批量结果做全部后处理（就地改写）。

1. 角色名中文化（CHARACTER.SILENT -> 静默猎手）
2. 候选 label 中文化（卡牌/遗物/事件文本选项）
3. 补 event_vars（事件动态变量实际值，从 .run 读）
4. 补 start_time（从 .run 读）
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config
VOCAB_DIR = config.vocab_dir()


def vars_of(ec):
    out = {}
    for k, v in (ec.get("variables") or {}).items():
        if not isinstance(v, dict):
            continue
        if v.get("string_value"):
            out[k] = v["string_value"]
        elif v.get("decimal_value"):
            out[k] = v["decimal_value"]
    return out


def run() -> int:
    data = config.data_dir()
    v = json.loads((VOCAB_DIR / "vocab.json").read_text(encoding="utf-8"))
    zhs = json.loads((VOCAB_DIR / "fair-localization-zhs.json").read_text(encoding="utf-8"))
    idx = {c: {n: i for i, n in enumerate(d["entries"])} for c, d in v["categories"].items()}
    T = zhs["tables"]
    events_tbl = T.get("events", {})

    def char_cn(name):
        n = name.split(".", 1)[1] if name.startswith("CHARACTER.") else name
        i = idx["character"].get(n)
        if i is None:
            return name
        return T.get("characters", {}).get(f"{n}.title", n)

    def label_cn(cid):
        if cid == "SKIP":
            return "跳过"
        if cid.startswith("CARD."):
            n = cid[5:]
            return T.get("cards", {}).get(f"{n}.title", n)
        if cid.startswith("RELIC."):
            n = cid[6:]
            return T.get("relics", {}).get(f"{n}.title", n)
        if cid.startswith("POTION."):
            n = cid[7:]
            return T.get("potions", {}).get(f"{n}.title", n)
        # 事件文本选项（full key 或 .title）
        if cid in events_tbl:
            return events_tbl[cid]
        if cid.endswith(".title"):
            return events_tbl.get(cid, cid.split(".")[-2] if "." in cid else cid)
        # 裸标识符：先遗物，再卡牌（Neow 的遗物选项如 ARCANE_SCROLL）
        if cid in idx["relic"]:
            return T.get("relics", {}).get(f"{cid}.title", cid)
        if cid in idx["card"]:
            return T.get("cards", {}).get(f"{cid}.title", cid)
        if cid in idx["potion"]:
            return T.get("potions", {}).get(f"{cid}.title", cid)
        return cid

    # .run -> {start_time, floor -> event_vars}
    run_meta_map = {}
    for f in config.find_run_files():
        try:
            run = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        stem = Path(f).stem
        per_floor = {}
        floor = 0
        for act in run.get("map_point_history", []):
            for room in act:
                floor += 1
                for ps in room.get("player_stats", []):
                    ecs = ps.get("event_choices") or []
                    if ecs:
                        per_floor[floor] = vars_of(ecs[0])
                        break
        run_meta_map[stem] = {"start_time": run.get("start_time"), "floors": per_floor}

    # 处理 data/reviews
    rd = data / "reviews"
    n = 0
    if rd.exists():
        for f in rd.glob("*.jsonl"):
            lines = [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
            rid = None
            for r in lines:
                if r["type"] == "run_meta":
                    rid = r["run_id"]
            base = (rid or f.stem).rsplit("-", 1)[0]
            rm = run_meta_map.get(base, {})
            floors = rm.get("floors", {})
            for r in lines:
                if r["type"] == "run_meta":
                    r["character"] = char_cn(r.get("character", ""))
                    if rm.get("start_time"):
                        r["start_time"] = rm["start_time"]
                else:
                    r["ctx"]["character"] = char_cn(r["ctx"].get("character", ""))
                    for c in r.get("candidates", []):
                        cid = c.get("id", "")
                        c["label"] = label_cn(cid)
                    ev = floors.get(r["floor"])
                    if ev:
                        r["event_vars"] = ev
                        n += 1
            f.write_text("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in lines) + "\n", encoding="utf-8")

    # runs.jsonl 角色名
    rf = data / "runs.jsonl"
    if rf.exists():
        runs = [json.loads(l) for l in rf.read_text(encoding="utf-8").splitlines() if l.strip()]
        for r in runs:
            r["character"] = char_cn(r.get("character", ""))
        rf.write_text("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in runs) + "\n", encoding="utf-8")
    print(f"后处理完成，event_vars 补了 {n} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
