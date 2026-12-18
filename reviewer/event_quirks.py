#!/usr/bin/env python3
"""event_quirks：声明式事件特性表 + 识别辅助。

把「每个事件的怪癖」集中在这里，reconstruct / postprocess 共用，
避免散落的 if/else。新增怪事件只需在 EVENT_QUIRKS 里加一行，不改业务代码。

字段：
  reroll_vars: 会被「再撑一会 / 重随」重新随机的事件变量。存档对每个选择都记
               最终值，第一屏的预览值已丢失，不应作为第一屏的 event_vars。
  auto_remove: 该事件的 cards_removed 是自动随机移除的结果（无选牌屏），
               不应生成「删牌」子决策。
"""
from __future__ import annotations

from typing import Any

EVENT_QUIRKS: dict[str, dict[str, Any]] = {
    "SLIPPERY_BRIDGE": {
        "reroll_vars": ["RandomCard"],
        "auto_remove": True,
    },
}


def detect_event_id(ps: dict) -> str | None:
    """从 player_stats 的 event_choices 标题识别事件 ID（如 SLIPPERY_BRIDGE）。"""
    for ec in ps.get("event_choices") or []:
        key = ec.get("title", {}).get("key", "") or ""
        for eid in EVENT_QUIRKS:
            if key.startswith(eid + ".") or key == eid:
                return eid
    return None


def quirks_for(ps: dict) -> dict[str, Any]:
    """返回该房间事件的特性 dict（无则空 dict）。"""
    eid = detect_event_id(ps)
    return EVENT_QUIRKS.get(eid, {}) if eid else {}
