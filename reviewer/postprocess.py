#!/usr/bin/env python3
"""postprocess：对 data 批量结果做后处理（就地改写）。

1. 角色名 / 候选 label 生成中英双语（zh + en）
2. 补 event_vars（事件动态变量实际值，从 .run 读）
3. 补 start_time（从 .run 读）
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from .event_quirks import quirks_for
from .i18n import t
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


def fill_vars(text: str, vars_: dict | None) -> str:
    """把候选标题/标签里的 {Var} 或 {Var:format} 替换为运行时值。"""
    if not text or not vars_:
        return text

    def repl(m):
        name = m.group(1)
        if name in vars_ and vars_[name] is not None:
            return str(vars_[name])
        return m.group(0)

    return re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)(:[^}]*)?\}", repl, text)


def run() -> int:
    data = config.data_dir()
    v = json.loads((VOCAB_DIR / "vocab.json").read_text(encoding="utf-8"))
    zhs = json.loads((VOCAB_DIR / "fair-localization-zhs.json").read_text(encoding="utf-8"))
    eng = json.loads((VOCAB_DIR / "fair-localization-eng.json").read_text(encoding="utf-8"))
    idx = {c: {n: i for i, n in enumerate(d["entries"])} for c, d in v["categories"].items()}
    T_zh, T_en = zhs["tables"], eng["tables"]

    def make_char_fn(T):
        def char(name):
            n = name.split(".", 1)[1] if name.startswith("CHARACTER.") else name
            if idx["character"].get(n) is None:
                return name
            return T.get("characters", {}).get(f"{n}.title", n)
        return char

    def make_label_fn(T, skip_label, remove_prefix, discard_prefix):
        events_tbl = T.get("events", {})
        modifiers_tbl = T.get("modifiers", {})
        rest_tbl = T.get("rest_site_ui", {})

        def base_name(cid):
            if cid.startswith("CARD."):
                raw = cid[5:]
                plus = raw[len(raw.rstrip("+")):]
                base = raw.rstrip("+")
                return T.get("cards", {}).get(f"{base}.title", base) + plus
            if cid.startswith("RELIC."):
                return T.get("relics", {}).get(f"{cid[6:]}.title", cid[6:])
            if cid.startswith("POTION."):
                return T.get("potions", {}).get(f"{cid[7:]}.title", cid[7:])
            if cid in idx["relic"]:
                return T.get("relics", {}).get(f"{cid}.title", cid)
            if cid in idx["card"]:
                return T.get("cards", {}).get(f"{cid}.title", cid)
            if cid in idx["potion"]:
                return T.get("potions", {}).get(f"{cid}.title", cid)
            return cid

        def label(cid, sec=None):
            if cid == "SKIP":
                return skip_label
            if cid.startswith("DISCARD."):
                return f"{discard_prefix}{base_name(cid[len('DISCARD.'):])}"
            if sec == "removal":
                return f"{remove_prefix}{base_name(cid)}"
            rn = rest_tbl.get(f"OPTION_{cid}.name")
            if rn:
                return rn
            if cid in events_tbl:
                return events_tbl[cid]
            if cid.endswith(".title"):
                if cid in events_tbl:
                    return events_tbl[cid]
                if cid in modifiers_tbl:
                    return modifiers_tbl[cid]
                return base_name(cid[:-6])
            return base_name(cid)
        return label

    char_zh = make_char_fn(T_zh)
    char_en = make_char_fn(T_en)
    label_zh = make_label_fn(T_zh, "跳过", "删牌·", "丢弃·")
    label_en = make_label_fn(T_en, "Skip", "Remove ", "Discard ")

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
                        ev = vars_of(ecs[0])
                        # 重随类事件（见 event_quirks）：第一屏预览值已被重随掉、
                        # 存档只记最终值，丢弃这些变量避免误导。
                        for var in quirks_for(ps).get("reroll_vars", []):
                            ev.pop(var, None)
                        per_floor[floor] = ev
                        break
        run_meta_map[stem] = {"start_time": run.get("start_time"), "floors": per_floor,
                           "character_raw": (run.get("players") or [{}])[0].get("character", "")}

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
                    raw = rm.get("character_raw") or r.get("character", "")
                    r["character"] = char_zh(raw)
                    r["character_en"] = char_en(raw)
                    if rm.get("start_time"):
                        r["start_time"] = rm["start_time"]
                else:
                    raw = rm.get("character_raw") or r["ctx"].get("character", "")
                    r["ctx"]["character"] = char_zh(raw)
                    r["ctx"]["character_en"] = char_en(raw)
                    ev = floors.get(r["floor"])
                    if ev:
                        r["event_vars"] = ev
                        n += 1
                    for c in r.get("candidates", []):
                        cid = c.get("id", "")
                        sec = c.get("section")
                        c["label"] = fill_vars(label_zh(cid, sec), ev)
                        c["label_en"] = fill_vars(label_en(cid, sec), ev)
            f.write_text("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in lines) + "\n", encoding="utf-8")

    # runs.jsonl 角色名
    rf = data / "runs.jsonl"
    if rf.exists():
        runs = [json.loads(l) for l in rf.read_text(encoding="utf-8").splitlines() if l.strip()]
        # 去重：同 run_id 只留一条（--force 或手动重跑会把同一局追加多遍）
        seen: set[str] = set()
        deduped: list[dict] = []
        for r in runs:
            rid = r.get("run_id")
            if rid in seen:
                continue
            seen.add(rid)
            deduped.append(r)
        for r in deduped:
            raw = run_meta_map.get(r.get("run_id", "").rsplit("-", 1)[0], {}).get("character_raw") or r.get("character", "")
            r["character"] = char_zh(raw)
            r["character_en"] = char_en(raw)
        rf.write_text("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in deduped) + "\n", encoding="utf-8")
    print(t(f"后处理完成（中英双语），event_vars 补了 {n} 条",
            f"Postprocess done (bilingual labels); filled event_vars for {n} entries"))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
