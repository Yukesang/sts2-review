"""config：跨平台路径探测（去硬编码）。

所有路径都能被环境变量覆盖，方便无头/CI 与其它安装形态：
  STS2_SAVES_DIR   游戏存档根目录（含 steam/ 子目录）
  STS2_VOCAB_DIR   vocab 目录
  STS2_MODELS_DIR  模型权重 .pt 目录
  STS2_PYTHON      SpireAdvisor 的 venv python
  STS2_DATA_DIR    输出 data 目录
  STS2_PORT        推理服务端口（默认 47802）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# 仓库根目录（reviewer/ 的上一级）
ROOT = Path(__file__).resolve().parent.parent

# vendored SpireAdvisor 推理服务代码（MIT，来自 YuuLuo/spire-advisor）
SERVER_DIR = ROOT / "third_party" / "spire-advisor" / "server"
# vendored vocab（pinned 到 STS2 v0.115.0）
VOCAB_DIR = ROOT / "vocab"

# 让 spire.* / protocol 可被 import
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

SERVER_PORT = int(os.environ.get("STS2_PORT", "47802"))


def data_dir() -> Path:
    """输出目录：项目内 ./data（gitignore）。"""
    env = os.environ.get("STS2_DATA_DIR")
    d = Path(env) if env else ROOT / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def game_save_roots() -> list[Path]:
    """返回可能的游戏存档根目录（其下含 steam/ 子目录）。"""
    roots: list[Path] = []
    home = Path.home()
    if sys.platform == "darwin":
        roots.append(home / "Library" / "Application Support" / "SlayTheSpire2")
    elif sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        roots += [appdata / "SlayTheSpire2", local / "SlayTheSpire2"]
    else:
        roots.append(home / ".local" / "share" / "SlayTheSpire2")
    env = os.environ.get("STS2_SAVES_DIR")
    if env:
        roots.insert(0, Path(env))
    return roots


def find_run_files() -> list[Path]:
    """扫描所有 .run 历史存档，按修改时间降序（新局在前）。

    覆盖 vanilla（steam/*/profile*/）与 modded（steam/*/modded/profile*/）两处；
    装了 SpireAdvisor 后新局会进 modded/。按文件名 stem 去重（同一局只留一份，
    取 mtime 较新的），排除镜像/嵌套 history/history。
    """
    found: dict[str, Path] = {}  # stem -> path
    for root in game_save_roots():
        steam = root / "steam"
        if not steam.is_dir():
            continue
        try:
            accounts = [p for p in steam.iterdir() if p.is_dir()]
        except OSError:
            accounts = []
        for account in accounts:
            profiles = list(account.glob("profile*"))
            profiles += list(account.glob("modded/profile*"))
            for profile in profiles:
                hist = profile / "saves" / "history"
                if not hist.is_dir():
                    continue
                for f in hist.glob("*.run"):
                    stem = f.stem
                    prev = found.get(stem)
                    try:
                        if prev is None or f.stat().st_mtime > prev.stat().st_mtime:
                            found[stem] = f
                    except OSError:
                        found.setdefault(stem, f)
    try:
        return sorted(found.values(), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return list(found.values())


def venv_python() -> Path | None:
    """SpireAdvisor 的 venv python（含 torch + numpy）。"""
    home = Path.home()
    candidates: list[Path] = []
    if sys.platform == "win32":
        candidates.append(home / ".spireadvisor" / "venv" / "Scripts" / "python.exe")
    else:
        candidates.append(home / ".spireadvisor" / "venv" / "bin" / "python")
    env = os.environ.get("STS2_PYTHON")
    if env:
        candidates.insert(0, Path(env))
    for c in candidates:
        if c.is_file():
            return c
    return None


def weights_dir() -> Path | None:
    """SpireAdvisor 的模型权重目录（含 .pt）。"""
    home = Path.home()
    candidates: list[Path] = []
    if sys.platform == "darwin":
        candidates.append(home / "Library" / "Application Support" / "SpireAdvisor" / "models")
        candidates.append(home / ".spireadvisor" / "models")
    elif sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        candidates.append(local / "SpireAdvisor" / "models")
    else:
        candidates.append(home / ".spireadvisor" / "models")
    env = os.environ.get("STS2_MODELS_DIR")
    if env:
        candidates.insert(0, Path(env))
    # 优先返回含 .pt 的目录
    for c in candidates:
        if c.is_dir() and any(c.glob("*.pt")):
            return c
    for c in candidates:
        if c.is_dir():
            return c
    return None


def find_weights() -> list[Path]:
    d = weights_dir()
    return sorted(d.glob("*.pt")) if d else []


def vocab_dir() -> Path:
    env = os.environ.get("STS2_VOCAB_DIR")
    return Path(env) if env else VOCAB_DIR
