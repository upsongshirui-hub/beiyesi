"""实验：让**平台（Python）自己**驱动 DSH 的 stdio JSON-RPC。

背景：桥（node）再起 DSH（node）时，管道 stdio 在本环境被拒 → `initialize` 超时；
而 Python 自己 `subprocess` 建管道是正常的（平台一贯如此）。所以试试这条路：
**Python 直接对着 DSH 说 JSON-RPC**，管道由 Python 建，桥那层不要了。

成功判据：`initialize` 能拿到 serverInfo。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DSH_HOME = Path(os.environ.get("DSH_HOME") or Path.home() / ".dsh")
DSH_BIN = DSH_HOME / "profiles" / "node_modules" / "@deepseek-ai" / "dsh" / "lib" / "bin.js"
PROFILE = "dsh-tools"
OVERLAY = DSH_HOME / "profiles" / PROFILE / "spike" / "jinke-video-overlay.yml"


def main() -> int:
    print(f"DSH_BIN={DSH_BIN.is_file()}")
    print(f"OVERLAY={OVERLAY.is_file()} {OVERLAY}")
    if not (DSH_BIN.is_file() and OVERLAY.is_file()):
        print("RESULT FAIL 前置文件缺失")
        return 1

    child = subprocess.Popen(
        ["node", str(DSH_BIN), "--profile", PROFILE, "--patch", str(OVERLAY)],
        cwd=str(ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", bufsize=1)
    frames: list[dict] = []
    stderr_lines: list[str] = []

    def reader():
        for line in child.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                frames.append(json.loads(line))
            except ValueError:
                pass

    def err_reader():
        for line in child.stderr:
            stderr_lines.append(line.rstrip())

    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=err_reader, daemon=True).start()

    def send(method: str, params: dict, request_id: int) -> None:
        child.stdin.write(json.dumps({"jsonrpc": "2.0", "id": request_id, "method": method,
                                      "params": params}) + "\n")
        child.stdin.flush()

    try:
        send("initialize", {"cwd": str(ROOT), "provider": "deepseek-official",
                            "model": "deepseek-flash"}, 1)
        deadline = time.time() + 60
        while time.time() < deadline:
            for frame in frames:
                if frame.get("id") == 1:
                    print(f"RESULT OK initialize -> {json.dumps(frame.get('result'))[:200]}")
                    print(f"RESULT error={frame.get('error')}")
                    return 0
            if child.poll() is not None:
                print(f"RESULT FAIL DSH 退出码={child.returncode}")
                print("STDERR " + " | ".join(stderr_lines[-6:])[:600])
                return 1
            time.sleep(0.3)
        print("RESULT FAIL initialize 超时（60s）")
        print("STDERR " + " | ".join(stderr_lines[-6:])[:600])
        return 1
    finally:
        try:
            child.stdin.close()
        except Exception:
            pass
        try:
            child.kill()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
