#!/usr/bin/env python3
"""review：一键入口。

流程：定位依赖 → 启动推理服务（如未运行）→ 增量推理 → 后处理 → meta → 生成自包含报告并打开。

用法（用 SpireAdvisor 的 venv python 运行）：
    python review.py              # 增量：只处理新局
    python review.py --force      # 忽略增量，全量重跑
    python review.py --limit 2    # 只跑最新 2 局（测试）
    python review.py --no-open    # 不自动打开浏览器
    python review.py --skip-infer # 跳过推理，只做后处理+meta+报告
"""
from __future__ import annotations

import argparse
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from reviewer import config
from reviewer import pipeline, postprocess, meta, report
from reviewer.weights import download_missing, prompt_models_dir


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def start_server(port: int) -> subprocess.Popen | None:
    """启动 advisor_server（后台）。若已在运行则返回 None。"""
    if _port_open("127.0.0.1", port):
        print(f"[服务] 已在运行 127.0.0.1:{port}，复用")
        return None
    py = config.venv_python()
    if py is None:
        raise SystemExit(
            "[错误] 未找到 SpireAdvisor 的 venv python（~/.spireadvisor/venv）。\n"
            "       请先安装 SpireAdvisor：https://github.com/YuuLuo/spire-advisor"
        )
    weights = config.find_weights()
    if not weights:
        prompt_models_dir()
        weights = config.find_weights()
    if not weights:
        print("[权重] 未找到模型权重，自动下载...")
        download_missing()
        weights = config.find_weights()
        if not weights:
            raise SystemExit(
                "[错误] 权重下载失败。请手动从 https://github.com/YuuLuo/spirenet/releases "
                "下载 .pt 放入 SpireAdvisor 模型目录后重试。"
            )
    cmd = [
        str(py), "-B", str(config.SERVER_DIR / "advisor_server.py"),
        "--vocab-dir", str(config.vocab_dir()),
        "--models-dir", str(config.weights_dir()),
        "--port", str(port),
        "--device", "auto",
        "--no-review",
    ]
    print(f"[服务] 启动: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(90):
        if _port_open("127.0.0.1", port):
            print(f"[服务] 就绪 127.0.0.1:{port}")
            return proc
        time.sleep(1)
    proc.kill()
    raise SystemExit("[错误] 推理服务启动超时（90s）。请检查 SpireAdvisor 是否安装完整。")


def _open(path: Path) -> None:
    webbrowser.open(path.as_uri())
    print(f"[看板] 已打开 {path}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=None, help="只跑最新 N 局")
    ap.add_argument("--force", action="store_true", help="忽略增量，全量重跑")
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--skip-infer", action="store_true", help="跳过推理，只做后处理+meta+报告")
    args = ap.parse_args()

    port = args.port or config.SERVER_PORT

    if not args.skip_infer:
        pending = pipeline.pending_files()
        if not pending and not args.force:
            print(f"[增量] 无新对局（已处理 {len(config.find_run_files())} 局），跳过推理")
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
                    print("[服务] 已停止")

    postprocess.run()
    meta.run()
    out = report.build_report()
    if not args.no_open:
        _open(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
