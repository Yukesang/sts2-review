#!/usr/bin/env python3
"""meta：生成复盘页用的 meta.json（卡牌/遗物/药水/事件/遭遇 的中英双语名 + 描述 + 属性）。"""
from __future__ import annotations

import json
import re

from . import config
from .i18n import t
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
    eng = json.loads((VOCAB_DIR / "fair-localization-eng.json").read_text(encoding="utf-8"))
    cat = json.loads((VOCAB_DIR / "catalog.json").read_text(encoding="utf-8"))
    T_zh, T_en = zhs["tables"], eng["tables"]

    meta = {"cards": {}, "relics": {}, "potions": {}, "encounters": {}, "events": {}}

    # 卡牌
    for cid, entries in cat["categories"]["card"].items():
        if not entries:
            continue
        ident = vocab["categories"]["card"]["entries"][int(cid)]
        e = entries[0]
        cz = T_zh.get("cards", {})
        ce = T_en.get("cards", {})
        meta["cards"][ident] = {
            "name": cz.get(f"{ident}.title", ident),
            "name_en": ce.get(f"{ident}.title", ident),
            "desc": clean(cz.get(f"{ident}.description", ""), e.get("vars", {})),
            "desc_en": clean(ce.get(f"{ident}.description", ""), e.get("vars", {})),
            "cost": e.get("energy_cost", -1),
            "type": e.get("type", ""),
            "rarity": e.get("rarity", ""),
            "keywords": e.get("keywords", []),
        }

    # 遗物 / 药水
    for ident in vocab["categories"].get("relic", {}).get("entries", []):
        cz = T_zh.get("relics", {}); ce = T_en.get("relics", {})
        meta["relics"][ident] = {
            "name": cz.get(f"{ident}.title", ident),
            "name_en": ce.get(f"{ident}.title", ident),
            "desc": clean(cz.get(f"{ident}.description", ""), {}),
            "desc_en": clean(ce.get(f"{ident}.description", ""), {}),
        }
    for ident in vocab["categories"].get("potion", {}).get("entries", []):
        cz = T_zh.get("potions", {}); ce = T_en.get("potions", {})
        meta["potions"][ident] = {
            "name": cz.get(f"{ident}.title", ident),
            "name_en": ce.get(f"{ident}.title", ident),
            "desc": clean(cz.get(f"{ident}.description", ""), {}),
            "desc_en": clean(ce.get(f"{ident}.description", ""), {}),
        }

    # 遭遇 / 事件 → {name, name_en}
    for ident in vocab["categories"].get("encounter", {}).get("entries", []):
        cz = T_zh.get("encounters", {}); ce = T_en.get("encounters", {})
        meta["encounters"][ident] = {
            "name": cz.get(f"{ident}.title", ident),
            "name_en": ce.get(f"{ident}.title", ident),
        }
    for ident in vocab["categories"].get("event", {}).get("entries", []):
        cz = T_zh.get("events", {}); ce = T_en.get("events", {})
        az = T_zh.get("ancients", {}); ae = T_en.get("ancients", {})
        meta["events"][ident] = {
            "name": cz.get(f"{ident}.title", az.get(f"{ident}.title", ident)),
            "name_en": ce.get(f"{ident}.title", ae.get(f"{ident}.title", ident)),
        }

    # 事件文本选项（full key 去 .title → {name, name_en, desc, desc_en}）
    ev_opts = {}
    evz = T_zh.get("events", {}); eve = T_en.get("events", {})
    for k, v in evz.items():
        if ".options." in k and k.endswith(".title"):
            base = k[:-6]
            ev_opts[base] = {
                "name": v,
                "name_en": eve.get(k, v),
                "desc": clean(evz.get(base + ".description", ""), {}),
                "desc_en": clean(eve.get(base + ".description", ""), {}),
            }
    meta["event_options"] = ev_opts

    out = config.data_dir() / "meta.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(t(f"写入 {out}  ({out.stat().st_size / 1024:.0f} KB)",
            f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB)"))
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
