"""真跑一次视频生成（T5.7）。

⚠️ **会产生真实费用**（异步、分钟级、按生成时长计费）。**只在用户明确批准时运行**，
且本脚本**只提交一次任务**，不做重试——视频不像 OCR，失败重试等于再花一笔钱。

它走的是**平台自己的代码路径**（`app.video.generate_video`）：桥 → DSH → MCP 工具 →
百炼 → 下载 → 媒体层，所以跑通就等于整条链路跑通。

用法：
    .venv\\Scripts\\python.exe tools\\verify_video_generation.py "<提示词>" [报告文件]
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.media_store import MediaStore  # noqa: E402
from app.video import generate_video, video_status  # noqa: E402


def main() -> int:
    prompt = sys.argv[1] if len(sys.argv) > 1 else (
        "教学片头：便利店的货架与收银台，订单曲线在屏幕上起伏，风格简洁专业的课程动画")
    report = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "artifacts" / "video-generation.txt"
    report.parent.mkdir(parents=True, exist_ok=True)

    settings = Settings()
    lines: list[str] = ["== 视频生成（真实计费，仅提交一次）=="]
    lines.append(f"状态：{video_status(settings)}")
    lines.append(f"提示词：{prompt}")
    lines.append(f"模型/分辨率：{settings.video_model} / {settings.video_size}")
    lines.append(f"媒体目录：{settings.media_storage_dir}")
    report.write_text("\n".join(lines), encoding="utf-8")   # 先落盘，便于中途观察

    store = MediaStore(settings.media_storage_dir)
    started = time.time()
    try:
        saved = generate_video(prompt, media_store=store, source_document_id="video-verification",
                               settings=settings)
    except Exception as error:      # noqa: BLE001 —— 如实记录失败原因
        lines.append(f"❌ 失败：{type(error).__name__}: {error}")
        details = getattr(error, "details", None)
        if details:
            lines.append(f"  细节：{json.dumps(details, ensure_ascii=False)[:1200]}")
        lines.append(f"耗时：{time.time() - started:.1f} 秒")
        report.write_text("\n".join(lines), encoding="utf-8")
        print(f"failed={error} details={details}")
        return 1

    lines.append("✅ 成功")
    for key in ("digest", "bytes", "media_type", "url", "model", "task_id", "elapsed_ms"):
        lines.append(f"  {key} = {saved.get(key)}")
    lines.append(f"  本地文件 = {store.path(saved['digest'], '.mp4')}")
    lines.append(f"  总耗时 = {time.time() - started:.1f} 秒")
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"ok digest={saved['digest']} bytes={saved['bytes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
