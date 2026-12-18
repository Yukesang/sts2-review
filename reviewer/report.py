#!/usr/bin/env python3
"""report：把 data/ 打包成自包含 report.html（数据内联，双击即开、可单独分享）。"""
from __future__ import annotations

import json
from pathlib import Path

from . import config
from .i18n import t


def build_texts() -> dict[str, str]:
    """把 data/ 读成 { "meta.json": str, "runs.jsonl": str, "reviews/*.jsonl": str }。"""
    data = config.data_dir()
    texts: dict[str, str] = {}
    m = data / "meta.json"
    if m.exists():
        texts["meta.json"] = m.read_text(encoding="utf-8")
    r = data / "runs.jsonl"
    if r.exists():
        texts["runs.jsonl"] = r.read_text(encoding="utf-8")
    reviews = data / "reviews"
    if reviews.is_dir():
        for f in sorted(reviews.glob("*.jsonl")):
            texts[f"reviews/{f.name}"] = f.read_text(encoding="utf-8")
    return texts


def build_report(out: Path | None = None) -> Path:
    """生成自包含 report.html，返回其路径。"""
    data = config.data_dir()
    texts = build_texts()
    js = "window.__STS2_DATA__ = " + json.dumps(
        texts, ensure_ascii=False, separators=(",", ":")
    ).replace("</", "<\\/") + ";"

    viewer = config.ROOT / "viewer" / "review_viewer.html"
    html = viewer.read_text(encoding="utf-8")
    inject = f"<script>{js}</script>"
    html = html.replace("<script>", inject + "\n<script>", 1)

    out = Path(out) if out else data / "report.html"
    out.write_text(html, encoding="utf-8")
    print(t(f"[报告] 生成 {out}（{out.stat().st_size / 1024 / 1024:.1f} MB）",
            f"[Report] generated {out} ({out.stat().st_size / 1024 / 1024:.1f} MB)"))
    return out


if __name__ == "__main__":
    p = build_report()
    print(t(f"双击即可打开: {p}", f"Double-click to open: {p}"))
