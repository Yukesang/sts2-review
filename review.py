#!/usr/bin/env python3
"""review：一键入口。

流程：定位依赖 → 启动推理服务（如未运行）→ 增量推理 → 后处理 → meta → 生成自包含报告并打开。

用法（用 SpireAdvisor 的 Python 运行；venv 或 Windows 便携版 py311）：
    python review.py              # 增量：只处理新局
    python review.py --force      # 忽略增量，全量重跑
    python review.py --limit 2    # 只跑最新 2 局（测试）
    python review.py --no-open    # 不自动打开浏览器
    python review.py --skip-infer # 跳过推理，只做后处理+meta+报告
    python review.py --install    # 只检查/选择/下载模型权重（Windows 安装脚本用）
"""
from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

# 兜底：确保项目根目录在 sys.path，`import reviewer` 无论从哪个目录 / 哪种方式调用都可用
# （Windows 便携版 py311 + 某些启动方式下脚本目录可能不自动进 sys.path，导致 import reviewer 失败）。
sys.path.insert(0, str(Path(__file__).resolve().parent))

from reviewer import config
from reviewer import pipeline, postprocess, meta, report
from reviewer.i18n import t
from reviewer.weights import download_missing, prompt_models_dir, ensure_weights


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def start_server(port: int) -> subprocess.Popen | None:
    """启动 advisor_server（后台）。若已在运行则返回 None。"""
    if _port_open("127.0.0.1", port):
        print(t(f"[服务] 已在运行 127.0.0.1:{port}，复用", f"[Server] already running on 127.0.0.1:{port}; reusing"))
        return None
    py = config.venv_python()
    if py is None:
        raise SystemExit(
            t(
                "[错误] 未找到 SpireAdvisor 的 Python 环境（venv 或 Windows 便携版 py311）。\n"
                "       请先安装 SpireAdvisor，并启动游戏一次，等它完成运行环境初始化后再运行本工具。\n"
                "       下载地址：https://github.com/YuuLuo/spire-advisor",
                "[ERROR] SpireAdvisor Python environment not found (venv or Windows portable py311).\n"
                "        Install SpireAdvisor first, then launch the game once so it finishes setting up its runtime, then run this tool again.\n"
                "        Download: https://github.com/YuuLuo/spire-advisor",
            )
        )
    weights = config.find_weights()
    if not weights:
        prompt_models_dir()
        weights = config.find_weights()
    if not weights:
        print(t("[权重] 未找到模型权重，自动下载...", "[Weights] No model weights found; downloading..."))
        download_missing()
        weights = config.find_weights()
        if not weights:
            raise SystemExit(
                t(
                    "[错误] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases "
                    "下载 .pt 放入 SpireAdvisor 模型目录后重试。",
                    "[ERROR] Weight download failed. Download .pt files from "
                    "https://github.com/YuuLuo/spirenet/releases into the SpireAdvisor models folder, then retry.",
                )
            )
    cmd = [
        str(py), "-B", str(config.SERVER_DIR / "advisor_server.py"),
        "--vocab-dir", str(config.vocab_dir()),
        "--models-dir", str(config.weights_dir()),
        "--port", str(port),
        "--device", "auto",
        "--no-review",
    ]
    print(t(f"[服务] 启动: {' '.join(cmd)}", f"[Server] starting: {' '.join(cmd)}"))
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        if _port_open("127.0.0.1", port):
            print(t(f"[服务] 就绪 127.0.0.1:{port}", f"[Server] ready on 127.0.0.1:{port}"))
            return proc
        time.sleep(1)
    proc.kill()
    raise SystemExit(t(
        "[错误] 推理服务启动超时（90s）。请检查 SpireAdvisor 是否安装完整。",
        "[ERROR] Inference server startup timed out after 90s. Please check that SpireAdvisor is installed correctly.",
    ))


def _open(path: Path) -> None:
    webbrowser.open(path.as_uri())
    print(t(f"[看板] 已打开 {path}", f"[Report] opened {path}"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=None, help=t("只跑最新 N 局", "only process the newest N runs"))
    ap.add_argument("--force", action="store_true", help=t("忽略增量，全量重跑", "ignore increment; reprocess everything"))
    ap.add_argument("--no-open", action="store_true", help=t("不自动打开浏览器", "do not open the browser automatically"))
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--skip-infer", action="store_true", help=t("跳过推理，只做后处理+meta+报告", "skip inference; only run postprocess + meta + report"))
    ap.add_argument("--install", action="store_true", help=t("只检查/选择/下载模型权重", "only check/choose/download model weights"))
    args = ap.parse_args()

    port = args.port or config.SERVER_PORT
    if args.install:
        return ensure_weights()

    if not args.skip_infer:
        pending = pipeline.pending_files()
        if not pending and not args.force:
            print(t(
                f"[增量] 无新对局（已处理 {len(config.find_run_files())} 局），跳过推理",
                f"[Incremental] No new runs ({len(config.find_run_files())} already processed); skipping inference",
            ))
        else:
            proc = start_server(port)
            try:
                pipeline.run(limit=args.limit, force=args.force, port=port)
            finally:
                if proc is not None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    print(t("[服务] 已停止", "[Server] stopped"))

    postprocess.run()
    meta.run()
    out = report.build_report()
    if not args.no_open:
        _open(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
