"""Prepare Chromium on a target without Edge, including Windows Server."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys

def main():
    edge = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"
    if os.name == "nt" and edge.is_file():
        print("教学视频画面渲染使用系统 Edge。", flush=True)
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        executable = Path(p.chromium.executable_path)
    if executable.is_file():
        print("教学视频 Chromium 已准备好。", flush=True)
        return
    print("正在安装教学视频画面渲染所需的 Chromium…", flush=True)
    subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)

if __name__ == "__main__":
    main()
