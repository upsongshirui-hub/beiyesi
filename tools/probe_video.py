"""真调一次视频生成，拿到确切错误（用户说"一直显示什么不符合字符之类的"）。

**会真实计费**：只在需要定位线上问题时运行。
    .venv\\Scripts\\python.exe tools\\probe_video.py
    .venv\\Scripts\\python.exe tools\\probe_video.py --prompt "自定义描述"
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.media_store import MediaStore  # noqa: E402
from app.video import video_status  # noqa: E402
from app.video_api import _compose_prompt, VideoRequest  # noqa: E402
from app.video import generate_video  # noqa: E402


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="")
    parser.add_argument("--size", default="")
    args = parser.parse_args()

    load_env(REPO_ROOT / "backend" / ".env")
    settings = Settings()
    print("[status]", video_status(settings))
    prompt = args.prompt.strip() or _compose_prompt(
        {"chapter_title": "第8章 经济网络分析与系统性风险", "filename": "测试教材.docx"},
        VideoRequest())
    print("[prompt]", repr(prompt))
    print("[chars] non-ascii positions:")
    for index, char in enumerate(prompt):
        if ord(char) > 0x7F or char in "\r\n\t":
            print(f"   pos {index}: {char!r} U+{ord(char):04X}")
    store = MediaStore(REPO_ROOT / "artifacts" / "probe-media")
    try:
        saved = generate_video(prompt, media_store=store, source_document_id="probe",
                               size=args.size or None, settings=settings)
    except Exception as exc:  # noqa: BLE001 - 探针就是要把原始错误打出来
        print("\\n[FAIL] 生成失败：", type(exc).__name__)
        for attribute in ("code", "message", "reason", "details"):
            value = getattr(exc, attribute, None)
            if value:
                print(f"   {attribute}: {value}")
        print("   原始信息:", str(exc)[:800])
        return 1
    print("\\n[OK] 生成成功：", {key: saved.get(key) for key in ("digest", "bytes", "model", "elapsed_ms")})
    return 0


if __name__ == "__main__":
    sys.exit(main())
