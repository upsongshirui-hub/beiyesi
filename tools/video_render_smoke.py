"""视频制作 v2：节点状态机与渲染器最小冒烟（真实跑一次渲染）。

用法（在仓库根目录）：
    .venv\\Scripts\\python.exe tools\\video_render_smoke.py          # 2 句，真实渲染
    .venv\\Scripts\\python.exe tools\\video_render_smoke.py --keep   # 保留帧便于排查

它验证：
1. manifest v2 的 **相对 audio_dir** 能解析；
2. 渲染产出 mp4 + srt，结束后 frame/part 被清理；
3. 取消标志能在分段边界停下（抛 RenderCancelled）；
4. `only=[1]` 只重渲第 2 句，第 1 句分段复用。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.teaching_video_render import (RenderCancelled, RenderOptions, probe,  # noqa: E402
                                       render)


def make_audio(path: Path, seconds: float) -> str:
    ffmpeg = REPO / "node_modules/ffmpeg-static/ffmpeg.exe"
    if not ffmpeg.is_file():
        ffmpeg = Path(shutil.which("ffmpeg") or "ffmpeg")
    subprocess.run([str(ffmpeg), "-nostdin", "-v", "error", "-y", "-f", "lavfi",
                    "-i", "anullsrc=r=48000:cl=stereo", "-t", str(seconds),
                    "-c:a", "libmp3lame", "-b:a", "128k", str(path)],
                   check=True, capture_output=True, timeout=60)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scene(digests: list[str]) -> dict:
    return {
        "id": "scene_1", "title": "测试讲解", "layout": "statement",
        "elements": [
            {"id": "el_title", "kind": "heading", "text": "第一句测试讲解"},
            {"id": "el_body", "kind": "text", "text": "这是视频制作冒烟测试的画面内容。"},
        ],
        "sentences": [
            {"speak": "第一句测试讲解", "caption": "第一句测试讲解", "audio_hash": digests[0],
             "actions": [{"type": "highlight", "element_id": "el_title"}]},
            {"speak": "第二句测试讲解", "caption": "第二句测试讲解", "audio_hash": digests[1],
             "actions": [{"type": "spotlight", "element_id": "el_body"}, {"type": "zoom", "element_id": "el_body"},
                                {"type": "underline", "element_id": "el_title"},
                                {"type": "compare", "element_id": "el_body", "second_element_id": "el_title"},
                                {"type": "callout", "element_id": "el_body", "text": "注意这里的对比"}]},
        ],
    }


def build_case(root: Path, with_cancel: bool = False) -> Path:
    case = root / ("cancel-case" if with_cancel else "case")
    audio_dir = case / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    digests = [make_audio(audio_dir / "a.mp3", 1.0), make_audio(audio_dir / "b.mp3", 1.2)]
    (audio_dir / f"{digests[0]}.mp3").write_bytes((audio_dir / "a.mp3").read_bytes())
    (audio_dir / f"{digests[1]}.mp3").write_bytes((audio_dir / "b.mp3").read_bytes())
    manifest = {
        "schema_version": 2, "version": "smoke", "size": "1280*720",
        "profile": "full", "images": {}, "audio_dir": "audio",
        "narration": {"scenes": [scene(digests)]},
        "options": {"keep_frames": False, "max_duration_seconds": 60},
    }
    (case / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    if with_cancel:
        (case / "render-cancel.flag").write_text("1", encoding="utf-8")
    return case


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print("  [ok]", message)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    root = REPO / "artifacts" / "video-smoke" / time.strftime("%H%M%S")
    root.mkdir(parents=True, exist_ok=True)
    print("[1] 准备样例：", root)

    case = build_case(root)
    result = render(case / "manifest.json", RenderOptions(keep_frames=args.keep))
    target = case / "teaching-video.mp4"
    print("[2] 首次渲染：", result["duration_seconds"], "秒")
    check(target.is_file() and target.stat().st_size > 1000, "产出 teaching-video.mp4")
    check(Path(result["output_path"]).resolve() == target.resolve(), "结果路径正确")
    check((case / "subtitles.srt").is_file(), "产出字幕 subtitles.srt")
    check(result["has_audio"] and result["has_subtitles"], "结果标记有音轨与字幕")
    check(len(list(case.glob("segment-*.mp4"))) == 2, "两句各一个分段")
    check(not list(case.glob("frame-*.png")), "默认清理帧图")
    check(not list(case.glob("*.part.mp4")), "清理半成品")
    info = probe(target)
    check(any(stream["codec_type"] == "audio" for stream in info["streams"]), "成片含音轨")
    srt = (case / "subtitles.srt").read_text(encoding="utf-8")
    check(srt.count("-->") == 2, "字幕两句时间轴")
    check("第二句测试讲解" in srt, "字幕内容来自 caption")
    clips = result.get("clips") or []
    check(len(clips) == 1, "按场景生成 1 段可嵌入课件的片段")
    check((case / clips[0]["path"]).is_file(), "片段文件存在")
    check(abs(clips[0]["duration_seconds"] - result["duration_seconds"]) < 0.2, "片段时长与成片一致")
    check((case / "clips.json").is_file(), "片段索引 clips.json 存在")

    print("[3] 单句重渲：只改第 2 句")
    first = case / "segment-0000.mp4"
    before = first.stat().st_mtime_ns
    second = case / "segment-0001.mp4"
    second.unlink()
    again = render(case / "manifest.json", RenderOptions(keep_frames=args.keep), only=[1])
    check(first.stat().st_mtime_ns == before, "第 1 句分段被复用（未重写）")
    check(second.is_file(), "第 2 句分段被重新生成")
    check(again["duration_seconds"] == result["duration_seconds"], "重渲后时长一致")

    print("[4] 取消：预置取消标志")
    cancelled = build_case(root, with_cancel=True)
    try:
        render(cancelled / "manifest.json", RenderOptions())
    except RenderCancelled:
        print("  [ok] 在分段边界抛出 RenderCancelled")
    else:
        raise AssertionError("取消标志未生效")
    check(not (cancelled / "teaching-video.mp4").is_file(), "取消后没有生成终稿")

    print("\n冒烟通过：", root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
