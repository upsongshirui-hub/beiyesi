"""视频生成（T5.7）：平台 → DSH → MCP 工具 → 百炼。

用户点名的方式就是这条："利用 dsh 调用百炼来做视频"。S1 已证明出进程驱动 + 结构化结果
可用，S2 已证明自写 MCP 工具能被注册并调用，所以这里只做平台侧的收尾：

1. 经 bridge 调 `generate_video`（提交 + 轮询，**分钟级、按量计费**）；
2. 把返回的 `video_url` **下载**下来（百炼的链接有 24 小时有效期，要尽快取走）；
3. 存进**媒体层**（`media_store`，内容哈希 + 独立目录，不进 JSON 目录），返回同源地址。

⚠️ 两条必须写清的边界：

* **视频是异步、分钟级、真花钱**的能力。按 §2.9 F1 它由教师**按需触发**，
  且"不生成视频不影响发布"——所以这里**没有**任何自动触发路径。
* **本模块不生成"便宜样片"**：想核对参数请用 `request_shape()`（零成本、只回请求形状）。
"""
from __future__ import annotations

import json
import hashlib
import os
import subprocess
import tempfile
import time
import shutil
from pathlib import Path
from typing import Any

from .core import AppError
from .mcp_client import call_tool, transport

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIDGE = REPO_ROOT / "tools" / "mcp" / "ocr_bridge.mjs"      # 通用工具桥（最初为 OCR 而写）
VIDEO_SERVER = REPO_ROOT / "tools" / "mcp" / "video_server.mjs"
# 下载上限：教学片段的量级是几十 MB；给足余量，但绝不允许无限拉。
MAX_DOWNLOAD_BYTES = 256 * 1024 * 1024


def video_status(settings=None) -> dict[str, Any]:
    return {"bridge": str(BRIDGE.relative_to(REPO_ROOT)).replace("\\", "/"),
            "execution_transport": transport(), "dsh_bridge": "tools/dsh/runtime.mjs",
            "server": str(VIDEO_SERVER.relative_to(REPO_ROOT)).replace("\\", "/"),
            "tool_present": VIDEO_SERVER.is_file(),
            "model": getattr(settings, "video_model", None),
            "size": getattr(settings, "video_size", None),
            "async_and_paid": True,
            "trigger": "教师按需触发；不生成视频不影响发布（§2.9 F1）",
            "note": "视频合成是异步任务、通常分钟级、按生成时长计费；本平台没有任何自动生成路径"}


def _call_bridge(tool: str, args: dict[str, Any], *, timeout: int) -> dict[str, Any]:
    return call_tool(VIDEO_SERVER, tool, args, timeout=timeout)


def request_shape(prompt: str, *, size: str | None = None, model: str | None = None,
                  settings=None) -> dict[str, Any]:
    """**零成本**核对将要发送的视频请求形状（不提交任务、不产生费用）。"""
    args: dict[str, Any] = {"prompt": prompt}
    if size or getattr(settings, "video_size", None):
        args["size"] = size or settings.video_size
    if model or getattr(settings, "video_model", None):
        args["model"] = model or settings.video_model
    return _call_bridge("video_request", args, timeout=180)


def generate_video(prompt: str, *, media_store, source_document_id: str,
                   size: str | None = None, model: str | None = None,
                   settings=None) -> dict[str, Any]:
    """教师按需触发的视频生成：提交 → 等待 → 下载 → 存进媒体层。

    **这是会产生真实费用的调用**；参数核对请先用 `request_shape()`。
    """
    args: dict[str, Any] = {"prompt": prompt, "wait": True}
    if size or getattr(settings, "video_size", None):
        args["size"] = size or settings.video_size
    if model or getattr(settings, "video_model", None):
        args["model"] = model or settings.video_model
    timeout = int(getattr(settings, "video_timeout_seconds", 900) or 900)
    if os.getenv("JINKE_MEDIA_TRANSPORT", "bl" if os.getenv("JINKE_MODEL_TRANSPORT") == "dsh" else "api") == "bl":
        args["source_document_id"] = source_document_id
        args["request_key"] = hashlib.sha256(json.dumps([source_document_id, args], sort_keys=True,
            ensure_ascii=False).encode()).hexdigest()
    result = _call_bridge("generate_video", args, timeout=timeout)

    video_url = result.get("video_url")
    if not video_url:
        raise AppError(503, "VIDEO_NO_URL", "视频任务没有返回可下载地址",
                       {"task_id": result.get("task_id"), "status": result.get("task_status")})
    data = _download(video_url)
    if os.getenv("JINKE_MEDIA_TRANSPORT", "bl" if os.getenv("JINKE_MODEL_TRANSPORT") == "dsh" else "api") == "bl" and args.get("size"):
        data = _normalize_video(data, args["size"])
    saved = media_store.save(data, suffix=".mp4",
                             meta={"source_document_id": source_document_id, "kind": "generated-video",
                                   "model": result.get("model") or model or getattr(settings, "video_model", None),
                                   "task_id": result.get("task_id"), "prompt": prompt[:500]})
    return {"digest": saved["digest"], "bytes": saved["bytes"], "media_type": saved["media_type"],
            "url": media_store.url(saved["digest"], source_document_id), "reused": saved["reused"],
            "model": saved.get("model"), "task_id": result.get("task_id"),
            "elapsed_ms": result.get("elapsed_ms"), "usage": result.get("usage"),
            "prompt": prompt[:500]}


def _normalize_video(data: bytes, size: str) -> bytes:
    """CLI models may ignore resolution; deliver the teacher's requested dimensions."""
    if size not in {'1280*720', '1920*1080', '720*1280', '1080*1920'}:
        raise AppError(422, 'VIDEO_SIZE_UNSUPPORTED', '不支持的视频分辨率')
    width, height = size.split('*')
    from .teaching_video_render import executable as media_executable
    executable = media_executable('ffmpeg')
    if not executable:
        raise AppError(503, 'VIDEO_RUNTIME_NOT_READY', '请准备平台视频处理工具后重试；已生成任务可复用')
    directory = REPO_ROOT / 'backend/data/media-tmp'
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='video-', dir=directory) as temporary:
        source, target = Path(temporary) / 'source.mp4', Path(temporary) / 'normalized.mp4'
        source.write_bytes(data)
        try:
            completed = subprocess.run([executable, '-nostdin', '-v', 'error', '-y', '-i', str(source),
                '-vf', f'scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2',
                '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-c:a', 'copy',
                '-movflags', '+faststart', str(target)], capture_output=True, timeout=180)
            if completed.returncode or not target.is_file():
                raise AppError(503, 'VIDEO_NORMALIZATION_FAILED', '视频尺寸处理失败；已生成任务可复用')
            return target.read_bytes()
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AppError(503, 'VIDEO_NORMALIZATION_FAILED', '视频尺寸处理未完成；已生成任务可复用') from exc


def _download_once(url: str) -> bytes:
    """下载一次（失败原样抛出，由外层决定是否重试）。"""
    import httpx
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=30.0), follow_redirects=True) as client:
        with client.stream("GET", url) as response:
            if response.status_code >= 400:
                raise AppError(503, "VIDEO_DOWNLOAD_FAILED", "视频下载失败",
                               {"status": response.status_code})
            declared = int(response.headers.get("content-length") or 0)
            if declared > MAX_DOWNLOAD_BYTES:
                raise AppError(422, "VIDEO_TOO_LARGE", "视频体积超过上限",
                               {"declared_bytes": declared, "limit": MAX_DOWNLOAD_BYTES})
            chunks, total = [], 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > MAX_DOWNLOAD_BYTES:
                    raise AppError(422, "VIDEO_TOO_LARGE", "视频体积超过上限",
                                   {"limit": MAX_DOWNLOAD_BYTES})
                chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise AppError(503, "VIDEO_EMPTY", "下载到的视频是空的")
    return data


def _download(url: str, *, attempts: int = 3) -> bytes:
    """下载百炼给的视频（链接 24 小时有效，要尽快取走）。

    **要重试**：实测模型侧已经成功、下载却被远端掐断（`WinError 10054 远程主机强迫关闭了
    一个现有的连接`）—— 教师看到的是"视频生成不了"，其实只是取件这一步抖了一下。
    这里最多重试 3 次（间隔 0.5s/1.5s），把瞬时网络故障吃掉；
    体积超限与 4xx 这类**确定性失败不重试**（重试也不会好，只会白等）。
    """
    import time as _time

    last: Exception | None = None
    for index in range(max(1, attempts)):
        try:
            return _download_once(url)
        except AppError as exc:
            if exc.code in {"VIDEO_TOO_LARGE", "VIDEO_EMPTY"}:
                raise
            details = exc.details or {}
            status = details.get("status")
            if isinstance(status, int) and 400 <= status < 500:
                raise
            last = exc
        except Exception as exc:  # noqa: BLE001 —— 网络类异常都值得再试一次
            last = exc
        if index < attempts - 1:
            _time.sleep(0.5 * (3 ** index))
    if isinstance(last, AppError):
        raise last
    raise AppError(503, "VIDEO_DOWNLOAD_FAILED", "视频下载失败（已重试 3 次）",
                   {"reason": str(last)[:200]}) from last
