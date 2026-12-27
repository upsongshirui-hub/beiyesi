"""Offline slide/audio renderer (v2). Every exported sentence requires real audio.

v2 变化（对齐《视频制作-核心分支流程优化方案》）：
- manifest 支持 `schema_version: 2`：`audio_dir` 可为相对路径（相对 manifest 所在目录），修换机失效；
- 渲染参数从 manifest 的 `options` / `RenderOptions` 传入：浏览器路径、字体、临时目录、帧保留、时长上限；
- 支持取消：产物目录出现 `render-cancel.flag` 时，在分段边界停下并抛 `RenderCancelled`；
- 支持单句重渲：`only=[0,3]` 只重做这几段（复用其余分段），会自动失效旧的终稿缓存；
- 成功后清理 frame / part / browser-temp，保留 segment（重渲复用）与 srt。
"""
from __future__ import annotations

import json
import mimetypes
import os
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
VERSION = "narrated-slides-v2"

# 默认字体/浏览器按“先找现有资源，再回退”的顺序解析，避免硬编码单一路径
LEGACY_FONT = "/assets/fonts/JinkeCJK-Regular.otf"
BRAND_FONT = "/assets/fonts/JinkeCJK-Regular.otf"
EDGE_CANDIDATES = (
    r"C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    r"C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    r"C:/Program Files/Google/Chrome/Application/chrome.exe",
    r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
)


class RenderCancelled(RuntimeError):
    """教师在任务运行期间取消了渲染。"""


class RenderError(RuntimeError):
    """渲染失败；message 里带阶段，便于前端与恢复逻辑判断。"""


@dataclass
class RenderOptions:
    browser_executable: str | None = None
    font_asset: str | None = None
    temp_dir: str | None = None
    keep_frames: bool = False
    skip_clips: bool = False
    encode_workers: int | None = None
    max_duration_seconds: float = 600.0
    screenshot_timeout_ms: int = 30_000
    page_timeout_ms: int = 60_000
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_manifest(cls, manifest: dict[str, Any]) -> "RenderOptions":
        raw = manifest.get("options") if isinstance(manifest.get("options"), dict) else {}
        raw_workers = raw.get("encode_workers")
        env_workers = os.getenv("JINKE_VIDEO_ENCODE_WORKERS")
        workers_val = raw_workers if raw_workers is not None else env_workers
        try:
            parsed_workers = int(workers_val) if workers_val not in (None, "") else None
        except (TypeError, ValueError):
            parsed_workers = None
        return cls(
            browser_executable=raw.get("browser") or os.getenv("JINKE_VIDEO_BROWSER") or None,
            font_asset=raw.get("font_asset") or os.getenv("JINKE_VIDEO_FONT_ASSET") or None,
            temp_dir=raw.get("temp_dir") or None,
            keep_frames=bool(raw.get("keep_frames", False)),
            skip_clips=bool(raw.get("skip_clips", False)),
            encode_workers=parsed_workers,
            max_duration_seconds=float(raw.get("max_duration_seconds", 600.0)),
            screenshot_timeout_ms=int(raw.get("screenshot_timeout_ms", 30_000)),
            page_timeout_ms=int(raw.get("page_timeout_ms", 60_000)),
            extra={key: value for key, value in raw.items()
                   if key not in {"browser", "font_asset", "temp_dir", "keep_frames", "skip_clips",
                                  "encode_workers", "max_duration_seconds", "screenshot_timeout_ms", "page_timeout_ms"}},
        )


def executable(name: str) -> str | None:
    local = ROOT / ".tools/ffmpeg/bin" / (name + (".exe" if os.name == "nt" else ""))
    if local.is_file():
        return str(local)
    system = shutil.which(name)
    if system:
        return system
    if name == "ffmpeg":
        bundled = ROOT / "node_modules/ffmpeg-static" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    elif name == "ffprobe" and os.name == "nt":
        import platform
        arch = "x64" if platform.machine().lower() in {"amd64", "x86_64"} else "ia32"
        bundled = ROOT / "node_modules/ffprobe-static/bin/win32" / arch / "ffprobe.exe"
    else:
        return None
    return str(bundled) if bundled.is_file() else None


def browser_executable(explicit: str | None = None) -> str | None:
    """返回一个真实存在的浏览器可执行文件；找不到则由 Playwright 用自己的 Chromium。"""
    candidates = [explicit, os.getenv("JINKE_VIDEO_BROWSER"), *EDGE_CANDIDATES]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def font_asset(explicit: str | None = None) -> str:
    """优先品牌字体，再回退旧字体；都不存在时仍返回旧路径（由浏览器回退系统字体）。"""
    for candidate in (explicit, BRAND_FONT, LEGACY_FONT):
        if not candidate:
            continue
        relative = candidate.removeprefix("/assets/")
        if (ROOT / "web" / relative).is_file():
            return candidate
    return explicit or LEGACY_FONT


def capability_detail() -> dict[str, Any]:
    """渲染能力自检：每个依赖单独给状态，前端不再只看到一个 ready 布尔。"""
    ffmpeg = executable("ffmpeg")
    ffprobe = executable("ffprobe")
    try:
        import importlib.util
        playwright = bool(importlib.util.find_spec("playwright"))
    except (ImportError, ValueError):
        playwright = False
    font = font_asset()
    font_ready = (ROOT / "web" / font.removeprefix("/assets/")).is_file()
    browser = browser_executable()
    return {
        "ffmpeg": {"ready": bool(ffmpeg), "path": ffmpeg},
        "ffprobe": {"ready": bool(ffprobe), "path": ffprobe},
        "playwright": {"ready": playwright},
        "browser": {"ready": bool(browser), "path": browser, "fallback": "Playwright 自带 Chromium"},
        "font": {"ready": font_ready, "asset": font},
        "ready": bool(ffmpeg and ffprobe and playwright),
    }


def probe(path: Path | str) -> dict[str, Any]:
    command = executable("ffprobe")
    if not command:
        raise RenderError("检查阶段：视频检查工具未准备好，请安装 FFmpeg")
    try:
        result = subprocess.run([command, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                                capture_output=True, check=True, timeout=30)
    except subprocess.CalledProcessError as exc:
        raise RenderError(f"检查阶段：无法读取媒体信息（{Path(path).name}）") from exc
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"检查阶段：读取媒体信息超时（{Path(path).name}）") from exc
    return json.loads(result.stdout)


def run_ffmpeg(args: list[str], timeout: int = 180, stage: str = "音画合成") -> None:
    command = executable("ffmpeg")
    if not command:
        raise RenderError("检查阶段：视频合成工具未准备好，请安装 FFmpeg")
    try:
        result = subprocess.run([command, "-nostdin", "-v", "error", "-y", *args],
                                capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"{stage}：ffmpeg 超过 {timeout} 秒未完成") from exc
    if result.returncode:
        tail = result.stderr.decode("utf-8", errors="replace")[-600:]
        raise RenderError(f"{stage}：{tail}")


def write_json(path: Path, value: Any) -> None:
    temporary = path.with_name(f"{path.name}.{uuid4().hex[:8]}.tmp")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def _frame_html(font: str) -> str:
    return f'''<!doctype html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="/assets/narration.css">
<link rel="stylesheet" href="/assets/vendor/katex/katex.min.css">
<script src="/assets/vendor/katex/katex.min.js"></script>
<style>
@font-face{{font-family:LessonCJK;src:url('{font}')}}
*{{box-sizing:border-box;animation:none!important;transition:none!important}}
html,body{{margin:0;overflow:hidden;font-family:LessonCJK,'Noto Sans CJK SC','PingFang SC','Microsoft YaHei',sans-serif}}
.narration-player{{margin:0;width:100vw;max-width:none;font-family:LessonCJK,'Noto Sans CJK SC','PingFang SC','Microsoft YaHei',sans-serif}}.nar-stage{{border-radius:0;width:100vw;height:100vh}}
.nar-subtitle span[data-nar-caption]{{color:white}}.nar-big-play{{display:none!important}}
.nar-chapters,.nar-controls,.nar-transcript{{display:none}}
</style></head><body><main id="root"></main><script type="module">
import {{paintNarrationVideo}} from '/assets/narration-video.js';
window.paint=(scene,index,number,images)=>paintNarrationVideo(document.querySelector('#root'),scene,index,number,images);
</script></body></html>'''


def resolve_audio_dir(manifest: dict[str, Any], directory: Path) -> Path:
    raw = str(manifest.get("audio_dir") or "").strip()
    if not raw:
        raise RenderError("准备阶段：清单缺少音频目录（audio_dir）")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = (directory / candidate).resolve()
    else:
        candidate = candidate.resolve()
    if not candidate.is_dir():
        raise RenderError(f"准备阶段：音频目录不存在（{candidate.name}）")
    return candidate


def _slots(manifest: dict[str, Any], directory: Path) -> list[tuple[int, int, Path, float]]:
    audio_dir = resolve_audio_dir(manifest, directory)
    narration = manifest.get("narration")
    if not isinstance(narration, dict) or not isinstance(narration.get("scenes"), list) or not narration["scenes"]:
        raise RenderError("准备阶段：讲稿为空，无法渲染")
    pending: list[tuple[int, int, Path]] = []
    unique_audio: dict[Path, float] = {}
    for scene_index, scene in enumerate(narration["scenes"]):
        for sentence_index, sentence in enumerate(scene.get("sentences") or []):
            digest = str(sentence.get("audio_hash") or "")
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                raise RenderError("准备阶段：有讲稿句子缺少配音，请先完成讲解配音")
            audio = audio_dir / f"{digest}.mp3"
            if not audio.is_file():
                raise RenderError("准备阶段：有讲稿句子的配音文件缺失，请先重新配音")
            pending.append((scene_index, sentence_index, audio))
            unique_audio.setdefault(audio, 0.0)

    def probe_audio(audio: Path) -> tuple[Path, float]:
        info = probe(audio)
        seconds = float(info["format"]["duration"])
        if seconds <= 0 or not any(stream["codec_type"] == "audio" for stream in info["streams"]):
            raise RenderError("准备阶段：讲解音频没有有效音轨")
        return audio, seconds

    audio_list = list(unique_audio)
    if len(audio_list) > 1:
        with ThreadPoolExecutor(max_workers=min(4, len(audio_list))) as pool:
            for audio, seconds in pool.map(probe_audio, audio_list):
                unique_audio[audio] = seconds
    elif audio_list:
        audio, seconds = probe_audio(audio_list[0])
        unique_audio[audio] = seconds

    return [(scene_index, sentence_index, audio, unique_audio[audio])
            for scene_index, sentence_index, audio in pending]


def _cleanup_assets(directory: Path, keep_frames: bool) -> None:
    for pattern in ("*.part.mp4", "final.part.mp4"):
        for path in directory.glob(pattern):
            try:
                path.unlink()
            except OSError:
                pass
    if keep_frames:
        return
    for path in directory.glob("frame-*.png"):
        try:
            path.unlink()
        except OSError:
            pass
    for path in directory.glob("temp-*.mp4"):
        try:
            path.unlink()
        except OSError:
            pass
    shutil.rmtree(directory / "browser-temp", ignore_errors=True)


def _remove_outputs(directory: Path, target: Path, completed: Path, only: list[int] | None, force: bool) -> None:
    if force:
        for path in directory.glob("segment-*.mp4"):
            try:
                path.unlink()
            except OSError:
                pass
    elif only:
        for index in only:
            path = directory / f"segment-{int(index):04d}.mp4"
            try:
                path.unlink()
            except OSError:
                pass
    else:
        return
    # 终稿与缓存必须一起失效，否则 render() 会直接短路返回旧结果
    for path in (target, completed):
        try:
            path.unlink()
        except OSError:
            pass


def render(manifest_path: Path | str, options: RenderOptions | None = None, *,
           only: list[int] | None = None, force: bool = False) -> dict[str, Any]:
    """渲染一份讲稿清单，返回结构化结果。

    - `only`: 只重渲这些句子的下标（0 起），其余分段复用；
    - `force`: 全部重渲；
    - 取消：目录里的 `render-cancel.flag` 出现后，在下一个分段边界抛 `RenderCancelled`。
    """
    manifest_path = Path(manifest_path).resolve()
    directory = manifest_path.parent
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RenderError("准备阶段：讲稿清单不存在") from exc
    except ValueError as exc:
        raise RenderError("准备阶段：讲稿清单不是有效 JSON") from exc
    options = options or RenderOptions.from_manifest(manifest)
    width, height = map(int, str(manifest.get("size") or "1280*720").split("*"))
    if (width, height) not in [(1280, 720), (1920, 1080)]:
        raise RenderError("准备阶段：教学视频支持横屏 720P 或 1080P")
    if not executable("ffmpeg"):
        raise RenderError("检查阶段：视频合成工具未准备好，请安装 FFmpeg")
    slots = _slots(manifest, directory)
    total_duration = sum(slot[3] for slot in slots)
    if not slots:
        raise RenderError("准备阶段：没有可渲染的句子")
    if total_duration > options.max_duration_seconds:
        raise RenderError(f"准备阶段：单次视频最长 {int(options.max_duration_seconds // 60)} 分钟，当前约 {int(total_duration // 60)} 分钟")
    narration = manifest["narration"]
    images = manifest.get("images") or {}
    if not isinstance(images, dict):
        raise RenderError("准备阶段：清单的图片映射格式不正确")

    target = directory / "teaching-video.mp4"
    completed = directory / "render-result.json"
    cancel_flag = directory / "render-cancel.flag"
    progress = directory / "render-progress.json"
    _remove_outputs(directory, target, completed, only, force)
    # 取消标志由调度层在“新任务/重试”时清理；渲染期间只读它，避免把刚收到的取消吞掉
    if completed.exists() and target.is_file():
        try:
            return json.loads(completed.read_text(encoding="utf-8"))
        except ValueError:
            pass
    _cleanup_assets(directory, keep_frames=False)

    font = font_asset(options.font_asset)
    frame_html = _frame_html(font)
    browser_path = browser_executable(options.browser_executable)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # noqa: D102 - 静默日志
            pass

        def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler 约定
            path = unquote(urlsplit(self.path).path)
            if path == "/frame":
                data, mime = frame_html.encode(), "text/html; charset=utf-8"
            else:
                if path.startswith("/assets/"):
                    file = (ROOT / "web" / path.removeprefix("/assets/")).resolve()
                    if not file.is_relative_to((ROOT / "web").resolve()):
                        self.send_error(404)
                        return
                elif path in images.values():
                    file = directory / "images" / Path(path).name
                else:
                    self.send_error(404)
                    return
                if not file.is_file():
                    self.send_error(404)
                    return
                data = file.read_bytes()
                mime = "text/javascript" if file.suffix == ".js" else (mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    temporary = Path(options.temp_dir) if options.temp_dir else directory / "browser-temp"
    temporary.mkdir(parents=True, exist_ok=True)
    previous_temp = {key: os.environ.get(key) for key in ("TEMP", "TMP")}
    os.environ["TEMP"] = os.environ["TMP"] = str(temporary)
    segments: list[Path] = [directory / f"segment-{index:04d}.mp4" for index in range(len(slots))]
    segment_durations: dict[int, float] = {}
    progress_lock = threading.Lock()
    encoded_done = 0
    try:
        from playwright.sync_api import sync_playwright

        def check_cancel(done_count: int | None = None) -> None:
            if cancel_flag.is_file():
                write_json(progress, {"stage": "已停止", "done": done_count if done_count is not None else encoded_done,
                                      "total": len(slots), "node": "render"})
                raise RenderCancelled("用户已停止视频制作")

        # 1. Reuse already-encoded valid segments and identify pending frames.
        pending_indices: list[int] = []
        for index, (_, _, _, seconds) in enumerate(slots):
            check_cancel(index)
            segment = segments[index]
            if segment.is_file():
                try:
                    saved = probe(segment)
                    seg_dur = float(saved["format"]["duration"])
                    if len(saved["streams"]) >= 2 and abs(seg_dur - seconds) < 0.15:
                        segment_durations[index] = seg_dur
                        encoded_done += 1
                        continue
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
            pending_indices.append(index)

        # 2. Phase A: Capture all pending slide frames in one Playwright pass, then close browser immediately.
        if pending_indices:
            has_images = bool(images)
            with sync_playwright() as driver:
                launch: dict[str, Any] = {"headless": True}
                if browser_path:
                    launch["executable_path"] = browser_path
                browser = driver.chromium.launch(**launch)
                try:
                    page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
                    page.set_default_timeout(options.page_timeout_ms)
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                    page.goto(base + "/frame", wait_until="load")
                    page.wait_for_function("typeof window.paint==='function'")
                    page.evaluate("async()=>{await document.fonts.ready}")
                    for pos, index in enumerate(pending_indices):
                        check_cancel(encoded_done)
                        scene_index, sentence_index, _, _ = slots[index]
                        write_json(progress, {"stage": "正在绘制讲解分镜画面", "done": pos,
                                              "total": len(pending_indices), "node": "render"})
                        scene = narration["scenes"][scene_index]
                        page.evaluate("([scene,index,number,images])=>window.paint(scene,index,number,images)",
                                      [scene, sentence_index, scene_index + 1, images])
                        if has_images:
                            page.evaluate("async()=>{const imgs=[...document.images];if(imgs.length)await Promise.all(imgs.map(i=>i.decode().catch(()=>{})))}")
                        frame = directory / f"frame-{index:04d}.png"
                        page.screenshot(path=str(frame), timeout=options.screenshot_timeout_ms)
                finally:
                    browser.close()

            # 3. Phase B: Encode pending segments in parallel with still-image H.264 flags and cache durations once.
            default_workers = min(4, max(2, os.cpu_count() or 2))
            max_workers = min(len(pending_indices), max(1, options.encode_workers or default_workers))
            ff_threads = "2" if max_workers > 1 else "0"

            def encode_segment(index: int) -> tuple[int, float]:
                nonlocal encoded_done
                check_cancel()
                _, _, audio, seconds = slots[index]
                frame = directory / f"frame-{index:04d}.png"
                segment = segments[index]
                partial = directory / f"segment-{index:04d}.part.mp4"
                run_ffmpeg(
                    ["-loop", "1", "-framerate", "2", "-i", str(frame), "-i", str(audio), "-t", str(seconds),
                     "-r", "25", "-c:v", "libx264", "-tune", "stillimage", "-preset", "veryfast", "-crf", "20",
                     "-threads", ff_threads,
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                     "-af", "apad", str(partial)],
                    stage=f"分段 {index + 1}/{len(slots)}",
                )
                os.replace(partial, segment)
                seg_dur = float(probe(segment)["format"]["duration"])
                with progress_lock:
                    encoded_done += 1
                    write_json(progress, {"stage": "正在合成讲解画面与声音", "done": encoded_done,
                                          "total": len(slots), "node": "render"})
                return index, seg_dur

            if max_workers == 1:
                for idx in pending_indices:
                    seg_idx, seg_dur = encode_segment(idx)
                    segment_durations[seg_idx] = seg_dur
            else:
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    futures = [pool.submit(encode_segment, idx) for idx in pending_indices]
                    for future in futures:
                        seg_idx, seg_dur = future.result()
                        segment_durations[seg_idx] = seg_dur

        check_cancel(len(slots))
        write_json(progress, {"stage": "正在汇总并检查音轨、字幕与时长",
                              "done": len(slots), "total": len(slots), "node": "verify"})
        listing = directory / "segments.txt"
        # 生成的固定文件名不含引号，不会注入 concat 指令
        listing.write_text("\n".join(f"file '{path.name}'" for path in segments), encoding="utf-8")
        partial = directory / "final.part.mp4"
        run_ffmpeg(["-f", "concat", "-safe", "1", "-i", str(listing), "-c", "copy",
                    "-movflags", "+faststart", str(partial)], stage="汇总阶段")
        info = probe(partial)
        streams = info["streams"]
        video = next((stream for stream in streams if stream["codec_type"] == "video"), None)
        sound = next((stream for stream in streams if stream["codec_type"] == "audio"), None)
        actual = float(info["format"]["duration"])
        if not video or not sound or abs(actual - total_duration) > max(1.5, len(slots) * 0.08):
            raise RenderError("检查阶段：导出音轨或音画时长检查未通过")
        os.replace(partial, target)

        def stamp(seconds: float) -> str:
            milliseconds = round(seconds * 1000)
            hours, remainder = divmod(milliseconds, 3_600_000)
            minutes, remainder = divmod(remainder, 60_000)
            whole, millis = divmod(remainder, 1000)
            return f"{hours:02d}:{minutes:02d}:{whole:02d},{millis:03d}"

        start = 0.0
        subtitles: list[str] = []
        for idx, ((scene_index, sentence_index, _, _), segment) in enumerate(zip(slots, segments)):
            seg_dur = segment_durations.get(idx)
            if seg_dur is None:
                seg_dur = float(probe(segment)["format"]["duration"])
                segment_durations[idx] = seg_dur
            end = start + seg_dur
            caption = narration["scenes"][scene_index]["sentences"][sentence_index].get("caption") or ""
            subtitles.append(f"{idx + 1}\n{stamp(start)} --> {stamp(end)}\n{caption}\n")
            start = end
        (directory / "subtitles.srt").write_text("\n".join(subtitles), encoding="utf-8")
        # 片段化：按场景把分段拼成可嵌入课件的短片段（首页独立视频可跳过以节省耗时与磁盘）
        clips: list[dict[str, Any]] = []
        if not options.skip_clips:
            clips_root = directory / "clips"
            clips_root.mkdir(exist_ok=True)
            clip_num = 0
            running_start = 0.0
            for scene_index, scene in enumerate(narration["scenes"]):
                scene_items = [(idx, segment) for idx, (slot, segment) in enumerate(zip(slots, segments))
                               if slot[0] == scene_index]
                if not scene_items:
                    continue
                clip_num += 1
                clip = clips_root / f"clip-{clip_num:02d}.mp4"
                scene_listing = directory / f"clip-{clip_num:02d}.txt"
                scene_listing.write_text("\n".join(f"file '{segment.name}'" for _, segment in scene_items),
                                         encoding="utf-8")
                run_ffmpeg(["-f", "concat", "-safe", "1", "-i", str(scene_listing),
                            "-c", "copy", "-movflags", "+faststart", str(clip)], stage=f"片段 {clip_num}")
                scene_listing.unlink(missing_ok=True)
                clip_info = probe(clip)
                clip_start = running_start
                running_start += sum(segment_durations[idx] for idx, _ in scene_items)
                clips.append({"index": clip_num, "scene_id": scene.get("id"),
                              "title": scene.get("title") or "",
                              "path": str(clip.relative_to(directory)),
                              "start_seconds": round(clip_start, 3),
                              "duration_seconds": round(float(clip_info["format"]["duration"]), 3),
                              "sentences": len(scene_items), "bytes": clip.stat().st_size})
            write_json(directory / "clips.json", {"clips": clips})
        result = {
            "output_path": str(target),
            "duration_seconds": round(actual, 3),
            "has_audio": True,
            "has_subtitles": True,
            "width": video["width"],
            "height": video["height"],
            "sentences": len(slots),
            "renderer": VERSION,
            "clips": clips,
            "font_asset": font,
            "browser": browser_path or "playwright-chromium",
            "options": {"keep_frames": options.keep_frames,
                        "skip_clips": options.skip_clips,
                        "max_duration_seconds": options.max_duration_seconds},
        }
        write_json(completed, result)
        write_json(progress, {"stage": "视频制作完成", "done": len(slots), "total": len(slots), "node": "publish"})
        _cleanup_assets(directory, keep_frames=options.keep_frames)
        return result
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        for key, value in previous_temp.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
