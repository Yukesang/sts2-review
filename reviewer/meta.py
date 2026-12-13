#!/usr/bin/env python3
"""meta：生成复盘页用的 meta.json（卡牌/遗物/药水/事件/遭遇 的中文名 + 描述 + 属性）。"""
from __future__ import annotations

import json
import re

from . import config
VOCAB_DIR = config.vocab_dir()


def clean(text: str, vars_: dict) -> str:
    """去 [gold]/[color] 标记，填充 {Var:...} 占位符为 base 值。"""
    if not text:
        return ""

    def repl(m):
        name = m.group(1)
        v = vars_.get(name)
        if isinstance(v, dict) and "base" in v:
            return str(v["base"])
        return m.group(0)

    text = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*):[^}]*\}", repl, text)
    text = re.sub(r"\[[^\]]*\]", "", text)
    return text.strip()


def run() -> int:
    vocab = json.loads((VOCAB_DIR / "vocab.json").read_text(encoding="utf-8"))
    zhs = json.loads((VOCAB_DIR / "fair-localization-zhs.json").read_text(encoding="utf-8"))
    cat = json.loads((VOCAB_DIR / "catalog.json").read_text(encoding="utf-8"))
    T = zhs["tables"]

    meta = {"cards": {}, "relics": {}, "potions": {}, "encounters": {}, "events": {}}

    # 卡牌
    for cid, entries in cat["categories"]["card"].items():
        if not entries:
            continue
        ident = vocab["categories"]["card"]["entries"][int(cid)]
        e = entries[0]
        t = T.get("cards", {})
        meta["cards"][ident] = {
            "name": t.get(f"{ident}.title", ident),
            "desc": clean(t.get(f"{ident}.description", ""), e.get("vars", {})),
            "cost": e.get("energy_cost", -1),
            "type": e.get("type", ""),
            "rarity": e.get("rarity", ""),
            "keywords": e.get("keywords", []),
        }

    # 遗物 / 药水
    for ident in vocab["categories"].get("relic", {}).get("entries", []):
        t = T.get("relics", {})
        meta["relics"][ident] = {
            "name": t.get(f"{ident}.title", ident),
            "desc": clean(t.get(f"{ident}.description", ""), {}),
        }
    for ident in vocab["categories"].get("potion", {}).get("entries", []):
        t = T.get("potions", {})
        meta["potions"][ident] = {
            "name": t.get(f"{ident}.title", ident),
            "desc": clean(t.get(f"{ident}.description", ""), {}),
        }

    # 遭遇 / 事件
    for ident in vocab["categories"].get("encounter", {}).get("entries", []):
        t = T.get("encounters", {})
        meta["encounters"][ident] = t.get(f"{ident}.title", ident)
    for ident in vocab["categories"].get("event", {}).get("entries", []):
        t = T.get("events", {})
        a = T.get("ancients", {})
        meta["events"][ident] = t.get(f"{ident}.title", a.get(f"{ident}.title", ident))

    # 事件文本选项（full key 去 .title → {name, desc}）
    ev_opts = {}
    evt = T.get("events", {})
    for k, v in evt.items():
        if ".options." in k and k.endswith(".title"):
            base = k[:-6]
            ev_opts[base] = {"name": v, "desc": clean(evt.get(base + ".description", ""), {})}
    meta["event_options"] = ev_opts

    out = config.data_dir() / "meta.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"写入 {out}  ({out.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
