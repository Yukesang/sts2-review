"""config：跨平台路径探测（去硬编码）。

所有路径都能被环境变量覆盖，方便无头/CI 与其它安装形态：
  STS2_SAVES_DIR   游戏存档根目录（含 steam/ 子目录）
  STS2_VOCAB_DIR   vocab 目录
  STS2_MODELS_DIR  模型权重 .pt 目录（默认自动探测 SpireAdvisor mod 配置/目录）
  STS2_PYTHON      SpireAdvisor 的 Python（venv 或 Windows 便携版 py311）
  STS2_DATA_DIR    输出 data 目录
  STS2_PORT        推理服务端口（默认 47802）
"""
from __future__ import annotations

import json
import os
import re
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
    """SpireAdvisor 的 Python（venv 或 Windows 便携版 py311，含 torch + numpy）。"""
    home = Path.home()
    candidates: list[Path] = []
    if sys.platform == "win32":
        candidates.append(home / ".spireadvisor" / "venv" / "Scripts" / "python.exe")
        # SpireAdvisor 在没有系统 Python 时会把依赖装进便携版 py311，而不是创建 venv
        candidates.append(home / ".spireadvisor" / "py311" / "python.exe")
    else:
        candidates.append(home / ".spireadvisor" / "venv" / "bin" / "python")
    env = os.environ.get("STS2_PYTHON")
    if env:
        candidates.insert(0, Path(env))
    for c in candidates:
        if c.is_file():
            return c
    return None


def _spireadvisor_data_dir() -> Path:
    """SpireAdvisor 的数据目录（Workshop 版的配置/模型所在处）。"""
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "SpireAdvisor"
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        return local / "SpireAdvisor"
    return home / ".spireadvisor"


def _default_weights_dir() -> Path:
    return _spireadvisor_data_dir() / "models"


def _steam_libraries() -> list[Path]:
    """Steam 库根目录（含 libraryfolders.vdf 中登记的外部库）。"""
    home = Path.home()
    roots: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam_path, _ = winreg.QueryValueEx(key, "SteamPath")
                if steam_path:
                    roots.append(Path(steam_path))
        except Exception:
            pass
        for name in ("ProgramFiles(x86)", "ProgramFiles"):
            base = os.environ.get(name)
            if base:
                roots.append(Path(base) / "Steam")
    elif sys.platform == "darwin":
        roots.append(home / "Library" / "Application Support" / "Steam")
    else:
        roots += [home / ".steam" / "steam", home / ".local" / "share" / "Steam"]

    libs: list[Path] = []
    seen: set[str] = set()

    def add(p: Path) -> None:
        try:
            key = str(p.resolve())
        except OSError:
            key = str(p)
        if key not in seen and p.is_dir():
            seen.add(key)
            libs.append(p)

    for root in roots:
        add(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        if not vdf.is_file():
            continue
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"((?:[^"\\]|\\.)*)"', text):
            raw = m.group(1).replace("\\\\", "\\").replace('\\"', '"')
            add(Path(raw))
    return libs


def _game_install_dirs() -> list[Path]:
    """通过 Steam 库定位《Slay the Spire 2》安装目录。"""
    out: list[Path] = []
    seen: set[str] = set()
    for lib in _steam_libraries():
        common = lib / "steamapps" / "common"
        if not common.is_dir():
            continue
        for name in ("Slay the Spire 2", "SlayTheSpire2"):
            p = common / name
            try:
                key = str(p.resolve())
            except OSError:
                key = str(p)
            if p.is_dir() and key not in seen:
                seen.add(key)
                out.append(p)
    return out


def _mod_install_dirs() -> list[Path]:
    """本地 mods/SpireAdvisor 安装目录（含 macOS .app 内部布局）。"""
    out: list[Path] = []
    seen: set[str] = set()
    for game in _game_install_dirs():
        for rel in (
            ("mods", "SpireAdvisor"),
            ("SlayTheSpire2.app", "Contents", "MacOS", "mods", "SpireAdvisor"),
        ):
            p = game.joinpath(*rel)
            try:
                key = str(p.resolve())
            except OSError:
                key = str(p)
            if p.is_dir() and key not in seen:
                seen.add(key)
                out.append(p)
    return out


def _mod_config_paths() -> list[Path]:
    """SpireAdvisor 可能的配置文件位置：Workshop 数据目录 + 本地 mods 安装目录。"""
    home = Path.home()
    paths = [
        _spireadvisor_data_dir() / "SpireAdvisor.config.json",
        home / ".spireadvisor" / "SpireAdvisor.config.json",
    ]
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        paths.append(appdata / "SpireAdvisor" / "SpireAdvisor.config.json")
    paths += [d / "SpireAdvisor.config.json" for d in _mod_install_dirs()]
    out: list[Path] = []
    seen: set[str] = set()
    for p in paths:
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def weights_candidates() -> list[Path]:
    """可能存放 .pt 的目录（按优先级/常见程度），用于探测和给用户排查提示。

    Windows 上 SpireAdvisor 的模型目录是 %LOCALAPPDATA%\\SpireAdvisor\\models，
    但很多教程/旧版本把权重放在 %USERPROFILE%\\.spireadvisor\\models 或 mod 的
    models 目录。这里全部覆盖，避免「明明有 .pt 却读不到」。
    """
    home = Path.home()
    out: list[Path] = []

    def add(p: Path) -> None:
        p = Path(p)
        try:
            key = str(p.resolve())
        except OSError:
            key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)

    seen: set[str] = set()
    add(_default_weights_dir())
    add(home / ".spireadvisor" / "models")
    add(ROOT / "models")
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local"))
        appdata = Path(os.environ.get("APPDATA") or (home / "AppData" / "Roaming"))
        add(local / "SpireAdvisor" / "models")
        add(appdata / "SpireAdvisor" / "models")
    for mod_dir in _mod_install_dirs():
        add(mod_dir / "models")
    for lib in _steam_libraries():
        root = lib / "steamapps" / "workshop" / "content" / "2868840"
        try:
            items = list(root.iterdir()) if root.is_dir() else []
        except OSError:
            items = []
        for item in items:
            if not item.is_dir():
                continue
            add(item / "models")
            add(item / "SpireAdvisor" / "models")
    return out


def _models_dir_from_config(path: Path) -> Path | None:
    """读 SpireAdvisor.config.json 的 models_dir；空字符串返回 None（auto）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    raw = data.get("models_dir")
    if not isinstance(raw, str) or not raw.strip():
        return None
    p = Path(os.path.expandvars(raw.strip())).expanduser()
    if not p.is_absolute():
        p = (path.parent / p).resolve()
    return p


def _config_weights_dir() -> Path | None:
    """SpireAdvisor 配置中自定义的 models_dir（最新修改的配置文件优先）。"""
    cfgs: list[tuple[float, Path]] = []
    for p in _mod_config_paths():
        try:
            if p.is_file():
                cfgs.append((p.stat().st_mtime, p))
        except OSError:
            continue
    cfgs.sort(key=lambda x: x[0], reverse=True)
    for _, cfg in cfgs:
        d = _models_dir_from_config(cfg)
        if d is not None:
            return d
    return None


def review_config_path() -> Path:
    """sts2-review 自己的用户配置（记住拖入的模型目录等）。"""
    return Path.home() / ".spireadvisor" / "sts2-review.json"


def saved_weights_dir() -> Path | None:
    """用户之前拖入并记住的权重目录；目录不存在则忽略。"""
    p = review_config_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    raw = data.get("models_dir")
    if not isinstance(raw, str) or not raw.strip():
        return None
    d = Path(os.path.expandvars(raw.strip())).expanduser()
    try:
        return d if d.is_dir() else None
    except OSError:
        return None


def save_weights_dir(path: Path) -> None:
    """记住用户选择的权重目录（写 ~/.spireadvisor/sts2-review.json）。"""
    p = review_config_path()
    data: dict = {}
    try:
        if p.is_file():
            old = json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(old, dict):
                data = old
        p.parent.mkdir(parents=True, exist_ok=True)
        data["models_dir"] = str(Path(path).expanduser())
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError):
        pass


def weights_dir() -> Path:
    """模型权重目录。

    优先级：STS2_MODELS_DIR 环境变量 > 用户拖入并记住的目录
    > SpireAdvisor.config.json 的 models_dir（且确实含 .pt）
    > 含 .pt 的候选目录（默认数据目录、~/.spireadvisor/models、
      %LOCALAPPDATA%/SpireAdvisor/models、本地 mods / Workshop 的 models）
    > 默认数据目录。
    """
    env = os.environ.get("STS2_MODELS_DIR")
    if env:
        return Path(env)
    saved = saved_weights_dir()
    if saved is not None and any(saved.glob("*.pt")):
        return saved
    configured = _config_weights_dir()
    if configured is not None and any(configured.glob("*.pt")):
        return configured
    for d in weights_candidates():
        try:
            if d.is_dir() and any(d.glob("*.pt")):
                return d
        except OSError:
            continue
    # 没有现成的 .pt 时，仍优先用用户选中/配置的目录作为下载目标
    if saved is not None:
        return saved
    if configured is not None:
        return configured
    return _default_weights_dir()


def find_weights() -> list[Path]:
    d = weights_dir()
    if not d.is_dir():
        return []
    return sorted(d.glob("*.pt"))


def vocab_dir() -> Path:
    env = os.environ.get("STS2_VOCAB_DIR")
    return Path(env) if env else VOCAB_DIR
