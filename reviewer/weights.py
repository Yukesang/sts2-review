#!/usr/bin/env python3
"""weights：从 YuuLuo/spirenet releases 自动下载 SpireNet 模型权重。

用法：
    python -m reviewer.weights                # 下载所有缺失的 .pt（缺几个下几个）
    python -m reviewer.weights --only SILENT  # 只补某个角色
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import config

RELEASE_API = "https://api.github.com/repos/YuuLuo/spirenet/releases/latest"


def _proxy() -> str | None:
    """代理：STS2_NO_PROXY 强制直连；否则环境变量优先，其次 git 的 http.proxy 配置。"""
    if os.environ.get("STS2_NO_PROXY"):
        return None
    for k in ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY"):
        v = os.environ.get(k)
        if v:
            return v
    try:
        out = subprocess.run(
            ["git", "config", "--get", "http.proxy"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        if out:
            return out
    except Exception:
        pass
    return None


def _opener() -> urllib.request.OpenerDirector:
    p = _proxy()
    if p:
        return urllib.request.build_opener(urllib.request.ProxyHandler({"http": p, "https": p}))
    return urllib.request.build_opener()


def _parse_models_input(raw: str) -> tuple[Path | None, str]:
    """把拖入/输入的路径文本解析成含 .pt 的目录；失败返回 (None, 错误消息)。"""
    text = raw.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1]
    candidates = [text]
    if sys.platform != "win32" and "\\" in text:
        candidates.append(re.sub(r"\\(.)", r"\1", text))
    path = None
    for cand in candidates:
        p = Path(cand).expanduser()
        try:
            if p.exists():
                path = p
                break
        except OSError:
            continue
    if path is None:
        return None, "路径不存在，请重新拖入。"
    folder = path.parent if path.is_file() and path.suffix.lower() == ".pt" else path
    if not folder.is_dir():
        return None, "这不是文件夹，请重新拖入。"
    pts = sorted(folder.glob("*.pt"))
    if not pts:
        return None, "该文件夹第一层没有 .pt 文件，请拖入包含 .pt 的文件夹。"
    return folder, f"已找到 {len(pts)} 个 .pt：{folder}"


def prompt_models_dir() -> Path | None:
    """终端交互兜底：选择「拖入含 .pt 的文件夹」或「自动下载权重」。

    返回用户选择的权重目录；返回 None 时调用方继续自动下载。
    """
    try:
        if not sys.stdin.isatty():
            return None
    except Exception:
        return None
    print()
    print("[权重] 未找到 .pt 模型文件。")
    while True:
        print("       1. 拖入含 .pt 的文件夹（或 .pt 文件）")
        print("       2. 自动下载权重")
        try:
            choice = input("       请选择 [1/2]（直接回车 = 2）: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if not choice or choice == "2":
            return None
        if choice == "1":
            try:
                raw = input("       把文件夹拖入本窗口后回车（直接回车返回上一步）: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return None
            if not raw:
                continue
        else:
            raw = choice  # 允许直接在第一层提示拖入路径
        folder, msg = _parse_models_input(raw)
        if folder is None:
            print("      ", msg)
            continue
        config.save_weights_dir(folder)
        os.environ["STS2_MODELS_DIR"] = str(folder)
        print("      ", msg)
        print("       已记住这个目录，下次会自动使用。")
        return folder


def list_release_assets() -> list[tuple[str, str, int]]:
    """返回 [(文件名, 下载URL, 字节数)]，仅 .pt。

    用 API 的 asset `url`（api.github.com，国内可直连）而非 browser_download_url
    （github.com，国内常被墙），配合 Accept: application/octet-stream 经 302 到 CDN，
    因此无需代理、无需 token 也能下载。
    """
    req = urllib.request.Request(RELEASE_API, headers={"User-Agent": "sts2-review"})
    with _opener().open(req, timeout=30) as r:
        data = json.loads(r.read().decode("utf-8"))
    return [
        (a["name"], a["url"], int(a["size"]))
        for a in data.get("assets", [])
        if a["name"].endswith(".pt")
    ]


def download_missing(target_dir: Path | None = None, *, only: list[str] | None = None) -> tuple[int, int]:
    """下载缺失的权重，返回 (已下载数, 需要数)。"""
    target = Path(target_dir) if target_dir else config.weights_dir()
    if target is None:
        print("[权重] 无法确定模型目录（请设置 STS2_MODELS_DIR）")
        return 0, 0
    target.mkdir(parents=True, exist_ok=True)

    assets = list_release_assets()
    if only:
        want = {x.upper() for x in only}
        assets = [a for a in assets if any(w in a[0].upper() for w in want)]
    todo = [(n, u, s) for (n, u, s) in assets if not (target / n).exists()]
    if not todo:
        print(f"[权重] 已齐全（{len(assets)} 个 .pt 都在 {target}）")
        return 0, 0

    total = sum(s for _, _, s in todo)
    print(f"[权重] 需下载 {len(todo)} 个，共 {total / 1024 / 1024:.0f} MB → {target}")
    op = _opener()
    got = 0
    for name, url, size in todo:
        dest = target / name
        tmp = target / (name + ".part")
        print(f"  下载 {name}（{size / 1024 / 1024:.0f} MB）...")
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "sts2-review", "Accept": "application/octet-stream"}
            )
            with op.open(req, timeout=180) as r, open(tmp, "wb") as f:
                total_sz = int(r.headers.get("Content-Length", 0)) or size
                done = 0
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if total_sz:
                        print(f"\r    {done / 1024 / 1024:6.1f} / {total_sz / 1024 / 1024:.1f} MB "
                              f"({done * 100 // total_sz}%)", end="", flush=True)
                print()
            tmp.rename(dest)
            got += 1
        except Exception as e:
            print(f"    ✗ 失败：{e}")
            if tmp.exists():
                tmp.unlink()
    return got, len(todo)


def main() -> int:
    only = None
    if "--only" in sys.argv:
        i = sys.argv.index("--only")
        only = sys.argv[i + 1:]
    if not config.find_weights():
        prompt_models_dir()
    got, need = download_missing(only=only)
    if need == 0 or got > 0:
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
