#!/usr/bin/env python3
"""Quick inspection tool for adding events to the review dashboard.

Examples (run from the repository root; system python is enough):

    python3 scripts/event_info.py SLIPPERY_BRIDGE THIS_OR_THAT
    python3 scripts/event_info.py THE_FUTURE_OF_POTIONS --runs

The script only reads the bundled localization, `vocab/event-details.json`, and
local `.run` history. It never changes files or starts the inference server.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from reviewer import config  # noqa: E402
from reviewer.meta import clean  # noqa: E402


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def load_tables(lang: str) -> dict:
    data = load_json(config.vocab_dir() / f"fair-localization-{lang}.json", {})
    return data.get("tables", {}).get("events", {})


def vars_of(ec: dict) -> dict:
    out = {}
    for key, value in (ec.get("variables") or {}).items():
        if not isinstance(value, dict):
            continue
        if value.get("string_value"):
            out[key] = value["string_value"]
        elif value.get("decimal_value"):
            out[key] = value["decimal_value"]
    return out


def print_localization(eid: str, zh: dict, en: dict) -> None:
    prefix = f"{eid}.pages."
    pages: dict[str, str] = defaultdict(str)
    options: dict[str, str] = defaultdict(str)
    for key, value in zh.items():
        if not key.startswith(prefix):
            continue
        if key.endswith(".description"):
            rest = key[len(prefix):]
            if ".options." not in rest:
                pages[rest.rsplit(".", 1)[0]] = value
        elif ".options." in key and key.endswith(".title"):
            options[key] = value

    print("  pages:")
    for page, value in sorted(pages.items()):
        print(f"    {page}: {clean(value, {})}")
    print("  options:")
    for key in sorted(options):
        base = key[:-6]
        locked = " [LOCKED]" if "LOCKED" in key else ""
        print(f"    {key}{locked}")
        print(f"      zh: {options[key]} — {clean(zh.get(base + '.description', ''), {})}")
        print(f"      en: {en.get(key, '')} — {clean(en.get(base + '.description', ''), {})}")


def print_runs(eid: str, limit: int) -> None:
    chosen = Counter()
    variables: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    files = 0
    rooms = 0
    for f in config.find_run_files():
        run = load_json(f, None)
        if not isinstance(run, dict):
            continue
        files += 1
        floor = 0
        for act in run.get("map_point_history", []):
            for room in act:
                floor += 1
                ps = (room.get("player_stats") or [{}])[0]
                ecs = ps.get("event_choices") or []
                if not ecs:
                    continue
                first_key = (ecs[0].get("title") or {}).get("key", "")
                if first_key.split(".", 1)[0] != eid:
                    continue
                rooms += 1
                ec = ecs[0]
                key = (ec.get("title") or {}).get("key", "?")
                chosen[key] += 1
                for var, value in vars_of(ec).items():
                    variables[key][var][value] += 1
    print(f"  runs: {rooms} event rooms across {files} scans")
    for key, n in chosen.most_common():
        print(f"    {key}: {n}")
        for var, counts in variables[key].items():
            samples = ", ".join(f"{value}×{count}" for value, count in counts.most_common(limit))
            print(f"      {var}: {samples}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("events", nargs="+", help="event IDs, e.g. SLIPPERY_BRIDGE")
    ap.add_argument("--runs", action="store_true", help="also print local .run occurrence/variable samples")
    ap.add_argument("--limit", type=int, default=6, help="max distinct variable values shown per variable")
    args = ap.parse_args()

    zh = load_tables("zhs")
    en = load_tables("eng")
    details = load_json(config.vocab_dir() / "event-details.json", {}).get("events", {})

    for eid in args.events:
        print(f"\n=== {eid}")
        print(f"  name: {zh.get(eid + '.title', eid)} / {en.get(eid + '.title', eid)}")
        detail = details.get(eid)
        if detail:
            print(f"  details: {json.dumps(detail, ensure_ascii=False)}")
        else:
            print("  details: (not in vocab/event-details.json yet)")
        print_localization(eid, zh, en)
        if args.runs:
            print_runs(eid, args.limit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
