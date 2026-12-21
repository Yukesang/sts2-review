#!/usr/bin/env python3
"""pipeline：批量把历史 .run 存档重建成 review 记录（SpireNet 复盘，增量）。

需要推理服务已在运行（advisor_server.py，连 127.0.0.1:<port>）。产出：
    <data>/runs.jsonl + <data>/reviews/<run_id>.jsonl
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import config
from .i18n import t
from .vocab import Vocab
from .reconstruct import RunReconstructor
from .tables import StateToTables, build_decision_frame
from protocol import AdvisorClient  # vendored（config 已把 server 加进 sys.path）

VOCAB_HASH = 0x82D83FD5
CATALOG_HASH = 0x94BE17D6


def label_for(vocab: Vocab, st: StateToTables, cand_id: str, table: str | None) -> str:
    """把候选 id（如 CARD.PREPARED / HEFTY_TABLET / POTION.X）转中文显示名（初值，后处理会覆盖）。"""
    if cand_id == "SKIP":
        return "跳过"
    for prefix, cat in (("CARD.", "card"), ("RELIC.", "relic"), ("POTION.", "potion")):
        if cand_id.startswith(prefix):
            raw = cand_id[len(prefix):]
            plus = raw[len(raw.rstrip("+")):]
            return vocab.name(cat, st.cid(cat, raw.rstrip("+"))) + plus
    if table == "relics":
        return vocab.name("relic", st.cid("relic", cand_id))
    if table == "cards":
        plus = cand_id[len(cand_id.rstrip("+")):]
        return vocab.name("card", st.cid("card", cand_id.rstrip("+"))) + plus
    if table == "potions":
        return vocab.name("potion", st.cid("potion", cand_id))
    # 事件文本 / 休息站选项：后处理负责本地化
    return cand_id


def _run_character(path: Path) -> str | None:
    """读 .run 的 players[0].character，用于按角色分组处理；失败返回 None。"""
    try:
        run = json.loads(Path(path).read_text(encoding="utf-8"))
        return run["players"][0].get("character") or None
    except Exception:
        return None


def group_by_character(files: list[Path]) -> list[Path]:
    """按角色分组（组间按首次出现顺序，组内保持原顺序），减少推理侧模型重载。"""
    groups: dict[str | None, list[Path]] = {}
    for f in files:
        p = Path(f)
        groups.setdefault(_run_character(p), []).append(p)
    out: list[Path] = []
    for ch in groups:
        out.extend(groups[ch])
    return out


def process_run(run_file: Path, st: StateToTables, vocab: Vocab, client: AdvisorClient, out_dir: Path, *, force: bool = False) -> str:
    """处理一局，返回 "ok" / "skip" / "empty" / "fail"。"""
    try:
        run = json.loads(run_file.read_text(encoding="utf-8"))
    except Exception as e:
        print(t(f"  [跳过] {run_file.name}: 解析失败 {e}", f"  [skip] {run_file.name}: parse failed {e}"))
        return "fail"
    rec = RunReconstructor(run, max_upgrade=st.max_upgrade, removable=st.removable)
    run_id = f"{run_file.stem}-{rec.build_id}"
    # 增量：已处理过就跳过
    if not force and (out_dir / "reviews" / f"{run_id}.jsonl").exists():
        return "skip"

    points = rec.reconstruct()
    if not points:
        return "empty"
    reviews = [{
        "type": "run_meta", "run_id": run_id, "schema_version": 1,
        "character": rec.character, "ascension": rec.ascension,
        "game_version": rec.build_id, "source": "run-reconstruction",
        "win": rec.win,
    }]
    seq = 0
    for p in points:
        p["character"] = rec.character
        p["ascension"] = rec.ascension
        try:
            frame = build_decision_frame(p, st, vocab_hash=VOCAB_HASH, catalog_hash=CATALOG_HASH, step_id=seq)
            resp = client.infer(seq, run_id, frame)
        except Exception as e:
            print(t(f"  [infer 失败] {run_id} #{p['floor']}: {e}", f"  [infer failed] {run_id} #{p['floor']}: {e}"))
            continue
        actions = resp.get("actions", [])
        if not actions:
            continue
        seq += 1
        cands = []
        cpoint = st.expanded_candidates(p)
        raw_chosen = {c["id"]: bool(c.get("chosen")) for c in p["candidates"]}

        def _mk(row, cid, label, *, chosen=None, section=None):
            a = next((x for x in actions if x["row"] == row), None)
            d = {
                "row": row, "id": cid, "label": label,
                "logit": a["logit"] if a else 0.0,
                "prob": a["prob"] if a else 0.0,
                "delta_logit": a["delta_logit"] if a else 0.0,
            }
            if chosen is not None:
                d["chosen"] = chosen
            if section:
                d["section"] = section
            return d
        if p["kind"] == "card_reward":
            for i, c in enumerate(cpoint):
                cands.append(_mk(i + 1, c["id"], label_for(vocab, st, c["id"], c.get("table"))))
            if any(x["row"] == 0 for x in actions):
                cands.append(_mk(0, "SKIP", "跳过"))
        elif p["kind"] == "potion_choice":
            for i, c in enumerate(cpoint):
                cands.append(_mk(i, c["id"], label_for(vocab, st, c["id"], c.get("table"))))
            cands.append(_mk(len(cpoint), "SKIP", "跳过"))
            # 满槽时补「丢弃已有药水」候选（对应 frame 里的 DISCARD_POTION 动作行）
            owned = p["ctx"].get("potions") or []
            slots = int(p["ctx"].get("potion_slots", 3))
            if len(owned) >= slots and owned:
                for j, pn in enumerate(owned):
                    cands.append(_mk(len(cpoint) + 1 + j, f"DISCARD.{pn}",
                                     f"丢弃·{label_for(vocab, st, pn, 'potions')}", section="discard"))
        else:
            for i, c in enumerate(cpoint):
                sec = c.get("section")
                cands.append(_mk(i, c["id"], label_for(vocab, st, c["id"], c.get("table") or sec),
                                chosen=raw_chosen.get(c["id"]) if sec else None, section=sec))
        # AI 首选 = prob 最高（与实时 SpireAdvisor 的 actions 排序一致）
        ai = max(cands, key=lambda c: c["prob"])
        # 删牌基准：SpireAdvisor 固定规则（诅咒 > 初始打击 > 初始防御 > 最低评分）。
        # 注意：实时是否采用该规则取决于 checkpoint 的 rules_mode（当前权重为 free，
        # 服务端不屏蔽其他行、mod 也只看 actions 首位；只有 mask/teach 才压成规则行）。
        # 所以这里只把规则存为「规则基准」，不覆盖 AI 首选，保持与游戏内推荐一致。
        rule_pick_id = None
        if p["kind"] == "card_select" and p.get("sub") == "removal":
            rule_pick_id = st.removal_rule_choice(p.get("character"), [c["id"] for c in cpoint])
            for cand, c in zip(cands, cpoint):
                cand["removal_class"] = st.removal_class(c["id"], p.get("character"))
                cand["removal_rating"] = st.removal_rating(c["id"])
        pick_id = p.get("player_pick")
        if p["kind"] == "shop":
            # 商店多选：player_pick 是「买/删的件」列表
            pick_ids = pick_id if isinstance(pick_id, list) else ([pick_id] if pick_id else [])
            pick_dl = None
        else:
            pick = next((c for c in cands if c["id"] == pick_id), None)
            pick_ids = pick_id
            pick_dl = pick["delta_logit"] if pick else None
        rec_out = {
            "type": "decision", "run_id": run_id, "schema_version": 1,
            "source": "run-reconstruction", "context_quality": "partial",
            "seq": seq, "floor": p["floor"], "act": p["act"],
            "decision_kind": p["kind"], "decision_sub": p.get("sub"),
            "node_model_id": p["node_model_id"],
            "ctx": p["ctx"], "candidates": cands,
            "ai_pick_id": ai["id"], "ai_pick_metric": "policy",
            "player_pick_id": pick_ids,
            "player_delta_logit": pick_dl,
            "rule_pick_id": rule_pick_id,
            "state_pwin": resp.get("pwin"), "state_value": resp.get("value"),
        }
        if p.get("event_trail"):
            rec_out["event_trail"] = p["event_trail"]
        reviews.append(rec_out)
    if seq == 0:
        return "empty"
    (out_dir / "reviews").mkdir(parents=True, exist_ok=True)
    (out_dir / "reviews" / f"{run_id}.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in reviews) + "\n",
        encoding="utf-8",
    )
    with (out_dir / "runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "run_id": run_id, "character": rec.character, "ascension": rec.ascension,
            "game_version": rec.build_id, "source": "run-reconstruction",
            "schema_version": 1, "file": f"reviews/{run_id}.jsonl",
        }, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(t(f"  ✓ {run_file.name} ({rec.build_id}, {rec.character}) → {seq} 个决策点",
            f"  ✓ {run_file.name} ({rec.build_id}, {rec.character}) → {seq} decisions"))
    return "ok"


def processed_stems(out_dir: Path | None = None) -> set[str]:
    """已处理过的 .run 文件 stem 集合（含「无决策」的空局）。"""
    out_dir = Path(out_dir) if out_dir else config.data_dir()
    done: set[str] = set()
    manifest = out_dir / ".processed.json"
    if manifest.exists():
        try:
            done = set(json.loads(manifest.read_text(encoding="utf-8")))
        except Exception:
            done = set()
    reviews = out_dir / "reviews"
    if reviews.exists():
        done |= {f.name.rsplit("-", 1)[0] for f in reviews.glob("*.jsonl")}
    return done


def pending_files(files: list[Path] | None = None, out_dir: Path | None = None) -> list[Path]:
    """尚未处理（需要推理）的 .run 文件。"""
    done = processed_stems(out_dir)
    src = files if files is not None else config.find_run_files()
    return [Path(f) for f in src if Path(f).stem not in done]


def run(files: list[Path] | None = None, *, out_dir: Path | None = None, limit: int | None = None,
        force: bool = False, host: str = "127.0.0.1", port: int | None = None) -> dict:
    out_dir = Path(out_dir) if out_dir else config.data_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    reviews_dir = out_dir / "reviews"
    manifest = out_dir / ".processed.json"

    if force:
        if reviews_dir.exists():
            for f in reviews_dir.glob("*.jsonl"):
                f.unlink()
        (out_dir / "runs.jsonl").unlink(missing_ok=True)
        manifest.unlink(missing_ok=True)

    done = processed_stems(out_dir)

    if files is None:
        files = config.find_run_files()
    files = [Path(f) for f in files]
    if limit:
        files = files[:limit]

    stats = {"ok": 0, "skip": 0, "empty": 0, "fail": 0}
    new_count = sum(1 for f in files if f.stem not in done)
    if force:
        pending = list(files)
    else:
        pending = [f for f in files if f.stem not in done]
        stats["skip"] = len(files) - len(pending)
    pending = group_by_character(pending)  # 同角色连续跑，避免反复 torch.load 权重

    vocab_dir = config.vocab_dir()
    vocab = Vocab.load(vocab_dir)
    st = StateToTables(vocab_dir)

    print(t(f"共 {len(files)} 个 .run 文件，已处理 {len(done)} 个，本次增量 {new_count} 个",
            f"{len(files)} .run files: {len(done)} already processed, {new_count} new"))
    with AdvisorClient(host, port or config.SERVER_PORT) as client:
        for f in pending:
            res = process_run(f, st, vocab, client, out_dir, force=force)
            stats[res] = stats.get(res, 0) + 1
            if res in ("ok", "empty"):
                done.add(f.stem)
    manifest.write_text(json.dumps(sorted(done), ensure_ascii=False), encoding="utf-8")
    print(t(
        f"完成：新增 {stats['ok']}，跳过 {stats['skip']}，无决策 {stats['empty']}，失败 {stats['fail']}。输出: {out_dir}",
        f"Done: new {stats['ok']}, skipped {stats['skip']}, empty {stats['empty']}, failed {stats['fail']}. Output: {out_dir}",
    ))
    return stats


def main() -> int:
    import os
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=None, help="只跑前 N 局")
    ap.add_argument("--runs-dir", default=None, help=".run 目录（默认自动探测游戏存档）")
    ap.add_argument("--vocab-dir", default=None, help="vocab 目录（默认 vendored）")
    ap.add_argument("--out-dir", default=None, help="输出目录（默认 ./data）")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--force", action="store_true", help="忽略增量，全量重跑")
    args = ap.parse_args()

    if args.vocab_dir:
        os.environ["STS2_VOCAB_DIR"] = args.vocab_dir
    if args.out_dir:
        os.environ["STS2_DATA_DIR"] = args.out_dir
    if args.port:
        os.environ["STS2_PORT"] = str(args.port)

    files = None
    if args.runs_dir:
        files = sorted(Path(args.runs_dir).glob("**/history/*.run"))
    run(files, limit=args.limit, force=args.force, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
