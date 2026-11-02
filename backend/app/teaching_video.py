"""Durable, owner-scoped export jobs for narrated teaching videos (pipeline v2).

任务模型见 `video_pipeline.py`：
- 任务记录（job.json）与流程检查点（nodes + 产物文件）分离；
- 节点按 `render → verify → publish` 推进，失败只重跑该节点，已完成分段复用；
- 支持取消（安全点退出，渲染进程在分段边界停下）与失败重试（保留已完成节点）；
- 事件落 `events.ndjson`，断线后可 `?after=seq` 补读；
- 远程/付费动作不自动重放（本文件不含远程；远程见 `video.py`）。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import threading
import time
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from .core import AppError, get_db, require_roles
from .generation_recovery import local_step, record_failure
from .mcp_client import call_tool, transport
from .teaching_video_render import (ROOT, VERSION, capability_detail, executable, probe,
                                    write_json)
from .video_pipeline import (DEFAULT_DEADLINE_SECONDS, RENDER_CALL_TIMEOUT_SECONDS, append_event,
                             judge_enabled, judge_prompt, preflight_narration,
                             begin_node, build_job, can_retry, error_kind_for, fail_node,
                             finish_node, node, node_summary, public_view, read_events,
                             remaining_seconds, reset_for_retry, set_node_progress, skip_node,
                             stop_reason, upgrade, versions)

router = APIRouter(tags=["教学视频"])

LESSON_SERVER = ROOT / "tools/mcp/lesson_video_server.mjs"


class TeachingVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    narration_id: str = Field(min_length=5, max_length=120)
    size: Literal["1280*720", "1920*1080"] = "1280*720"


class VideoJobs:
    """JSON 文件 + 内存索引的任务仓库（单进程假设，与现有平台一致）。"""

    def __init__(self, directory, repository=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.items: dict[str, dict[str, Any]] = {}
        self.repository = repository
        if repository is not None:
            from .generation_queue import DatabaseJobs
            self.items = DatabaseJobs(repository, 'video', self.directory)
        for path in self.directory.glob("vjob_*/job.json"):
            try:
                job = upgrade(json.loads(path.read_text(encoding="utf-8")))
                if job.get('job_id') != path.parent.name:
                    continue
                if repository is not None:
                    maximum = int(job.get('event_seq') or 0)
                    try:
                        for line in (path.parent/'events.ndjson').read_text(encoding='utf-8').splitlines():
                            try:
                                maximum = max(maximum, int(json.loads(line).get('seq') or 0))
                            except (ValueError, TypeError, AttributeError):
                                continue
                    except OSError:
                        pass
                    job['event_seq'] = maximum
                    repository.save('video', self.directory, job, importing=True)
                    continue
                if job.get("status") in {"queued", "running", "retrying"}:
                    # 进程重启：不判死，标成可恢复失败，由 generation_recovery 决定续跑
                    from .video_pipeline import mark_worker_restarted
                    mark_worker_restarted(job)
                    write_json(path, job)
                self.items[job["job_id"]] = job
            except (OSError, ValueError, KeyError):
                pass

    def save(self, job: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            folder = self.directory / job["job_id"]
            folder.mkdir(parents=True, exist_ok=True)
            job["updated_at"] = datetime.now(timezone.utc).isoformat()
            if self.repository is not None:
                self.repository.save('video', self.directory, job)
            else:
                self.items[job["job_id"]] = job
                write_json(folder / "job.json", job)
        return job

    def owned(self, job_id: str, actor) -> dict[str, Any]:
        job = self.items.get(job_id)
        if not job or job["owner_id"] != actor.id or job["tenant_id"] != actor.tenant_id:
            raise AppError(404, "VIDEO_JOB_NOT_FOUND", "视频任务不存在")
        return job

    def find_idempotent(self, key: str) -> dict[str, Any] | None:
        if not key:
            return None
        for job in self.items.values():
            if job.get("idempotency_key") == key and job.get("status") in {"queued", "running", "succeeded"}:
                return job
        return None


def jobs(request) -> VideoJobs:
    if not hasattr(request.app.state, "teaching_video_jobs"):
        request.app.state.teaching_video_jobs = VideoJobs(
            Path(request.app.state.settings.qmd_storage_dir).parent / "video-jobs",
            getattr(request.app.state, 'generation_repository', None))
    store = request.app.state.teaching_video_jobs
    store.app_state = request.app.state
    return store


def capability() -> dict[str, Any]:
    detail = capability_detail()
    return {"ready": detail["ready"], "has_audio": True, "has_subtitles": True,
            "judge": judge_enabled(), "max_render": int(os.getenv("JINKE_VIDEO_MAX_RENDER", "2") or 2),
            "duration_hint": "支持约 1／2 分钟，实际时长以配音为准",
            "hint": "按教师需求独立制作带讲解和字幕的视频，课件参考和插入均为可选。",
            "dependencies": detail}


def _progress_from_disk(store: VideoJobs, job: dict[str, Any]) -> dict[str, Any] | None:
    path = store.directory / job["job_id"] / "render-progress.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def public_job(store: VideoJobs, job: dict[str, Any]) -> dict[str, Any]:
    view = public_view(job)
    if job.get("status") == "running":
        disk = _progress_from_disk(store, job)
        if disk:
            view["progress"] = {**(view.get("progress") or {}), **disk}
    return view


# ---------------------------------------------------------------- 任务创建

def _prepare_manifest(app_state, folder: Path, item, body, snapshot, narration_store) -> dict[str, Any]:
    """把讲解快照、教材图片与音频目录写成 v2 manifest；返回 manifest。"""
    from .qmd import source_media_response
    image_dir = folder / "images"
    image_dir.mkdir(exist_ok=True)
    images: dict[str, str] = {}
    for scene in snapshot["scenes"]:
        for element in scene.get("elements") or []:
            if element.get("kind") != "image":
                continue
            asset = element.get("asset_path") or ""
            response = source_media_response(app_state.qmd_store, item, asset)
            if not response.media_type.startswith("image/"):
                raise AppError(422, "VIDEO_IMAGE_UNSUPPORTED", "讲解原图无法安全导出")
            name = hashlib.sha256(asset.encode()).hexdigest() + Path(asset).suffix.lower()
            (image_dir / name).write_bytes(response.body)
            images[asset] = "/images/" + name
    return {"schema_version": 2, "version": VERSION, "narration": snapshot, "size": body.size,
            "images": images, "audio_dir": str(narration_store.audio_dir.resolve())}


@router.get("/source-documents/{source_id}/teaching-video-jobs")
def list_jobs(source_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    from .video_api import _source
    _source(request, source_id, actor)
    store = jobs(request)
    with store.lock:
        owned = [public_job(store, job) for job in store.items.values()
                 if job.get("source_document_id") == source_id
                 and job.get("owner_id") == actor.id and job.get("tenant_id") == actor.tenant_id]
    return {"items": sorted(owned, key=lambda item: (item.get("created_at") or "", item["job_id"]))}


@router.get("/teaching-video-jobs/{job_id}")
def read_job(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    store = jobs(request)
    return public_job(store, store.owned(job_id, actor))


@router.get("/teaching-video-jobs/{job_id}/events")
def job_events(job_id: str, request: Request, after: int = 0,
               actor=Depends(require_roles("teacher", "admin"))):
    store = jobs(request)
    job = store.owned(job_id, actor)
    events = read_events(store, job_id, after=max(0, int(after)))
    return {"job_id": job_id, "after": max(0, int(after)), "event_seq": job.get("event_seq", 0),
            "items": events}


@router.post("/source-documents/{source_id}/teaching-video-jobs", status_code=202)
def create_job(source_id: str, body: TeachingVideoRequest, request: Request,
               background_tasks: BackgroundTasks,
               idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
               actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    from .narration import _store, _section_entries, _undubbed
    from .video_api import _source

    item = _source(request, source_id, actor)
    narration_store = _store(request)
    record = narration_store.get(body.narration_id, actor)
    if record["source_document_id"] != source_id:
        raise AppError(404, "NARRATION_NOT_FOUND", "找不到这份教材的讲解")
    entry = next((entry for entry in _section_entries(item) if entry["section_block_id"] == record["section_block_id"]), None)
    if not entry or entry["fingerprint"] != record["content_fingerprint"]:
        raise AppError(409, "VIDEO_NARRATION_STALE", "小节内容已修改，请先更新讲解并确认")
    if record["status"] != "ready" or _undubbed(record):
        raise AppError(409, "VIDEO_NARRATION_NOT_READY", "请先在讲解演示中完成配音并确认，教学视频必须带语音")
    if not capability()["ready"]:
        raise AppError(503, "VIDEO_RUNTIME_NOT_READY", "教学视频处理工具尚未准备好")
    from .budget import assert_paid_capacity, paid_submission, record_paid_attempt
    for scene in record["scenes"]:
        for sentence in scene["sentences"]:
            narration_store.audio_path(sentence["audio_hash"])

    snapshot = deepcopy(record)
    issues = preflight_narration(snapshot)
    if issues:
        raise AppError(422, "VIDEO_PREFLIGHT_FAILED", "视频前置检查未通过，请先修正讲稿或配音", {"issues": issues[:20]})
    key = hashlib.sha256(json.dumps([VERSION, actor.tenant_id, actor.id, source_id, body.size, snapshot],
                                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]
    job_id = "vjob_" + key
    db.commit()
    store = jobs(request)
    with paid_submission(request), store.lock:
        if idempotency_key:
            existing = store.find_idempotent(idempotency_key)
            if existing and existing.get("owner_id") == actor.id:
                return public_job(store, existing)
        previous = store.items.get(job_id)
        if previous and previous.get("status") in {"queued", "running", "retrying", "succeeded"}:
            return public_job(store, previous)
        assert_paid_capacity(request, action="教学视频生成")
        if previous:
            # 同内容的历史失败/取消任务：原地重试，复用已完成的分段与配音
            reset_for_retry(previous)
            job = previous
            job.update(request=body.model_dump() if hasattr(body, "model_dump") else dict(body), narration_id=body.narration_id)
        else:
            job = build_job(
                job_id=job_id, kind="lesson_video", tenant_id=actor.tenant_id, owner_id=actor.id,
                source_document_id=source_id, narration_id=body.narration_id,
                request=body.model_dump() if hasattr(body, "model_dump") else dict(body),
                idempotency_key=idempotency_key or job_id,
                trace_id="tr_" + hashlib.sha256((job_id + str(datetime.now(timezone.utc))).encode()).hexdigest()[:16],
            )
        record_paid_attempt(job)
        job["_narration"] = snapshot
        store.save(job)
    folder = store.directory / job_id
    folder.mkdir(parents=True, exist_ok=True)
    try:
        (folder / "render-cancel.flag").unlink()
    except OSError:
        pass
    try:
        begin_node(job, "prepare_manifest")
        append_event(store, job, "stage_changed", node_name="prepare_manifest",
                     message="开始准备讲解画面与清单")
        manifest = _prepare_manifest(request.app.state, folder, item, body, snapshot, narration_store)
        write_json(folder / "manifest.json", manifest)
        finish_node(job, "prepare_manifest", artifact={"manifest": "manifest.json",
                                                       "images": len(manifest["images"]),
                                                       "size": body.size})
        append_event(store, job, "progress", node_name="prepare_manifest",
                     message=f"清单完成，共 {len(manifest['images'])} 张教材图片")
    except AppError:
        fail_node(job, "prepare_manifest", "VIDEO_MANIFEST_FAILED", "教学画面素材准备失败，请检查讲解中的教材图片")
        store.save(job)
        raise
    except Exception as exc:  # noqa: BLE001 - 素材准备失败要给出可读原因
        record_failure(job, exc, folder)
        fail_node(job, "prepare_manifest", job.get("error_code") or "VIDEO_MANIFEST_FAILED",
                  job.get("error") or "教学画面素材准备失败", kind="permanent")
        store.save(job)
        raise AppError(500, job.get("error_code") or "VIDEO_MANIFEST_FAILED",
                       job.get("error") or "教学画面素材准备失败") from exc
    db.commit()
    dispatch(request, background_tasks, store, job)
    return public_job(store, job)


# ---------------------------------------------------------------- 执行

def _finalize_cancelled(store: VideoJobs, job: dict[str, Any]) -> None:
    for item in job.get("nodes") or []:
        if item.get("status") == "running":
            item.update(status="pending", error={"code": "VIDEO_CANCELLED", "kind": "permanent"})
    job.update(status="cancelled", error=None, error_code="VIDEO_CANCELLED", error_kind="permanent",
               error_details=None, progress={"stage": "已停止", "done": 0, "total": 1})
    append_event(store, job, "cancelled", message="教师停止视频制作；已生成的分段会保留，重新制作时复用")
    store.save(job)


def _touch_cancel_flag(store: VideoJobs, job: dict[str, Any]) -> None:
    try:
        (store.directory / job["job_id"] / "render-cancel.flag").write_text("1", encoding="utf-8")
    except OSError:
        pass


def _render_gate(store: VideoJobs) -> asyncio.Semaphore:
    """渲染并发闸门：默认 2，可用 JINKE_VIDEO_MAX_RENDER 调整；只影响排队，不改变单任务行为。"""
    loop = asyncio.get_running_loop()
    gate = getattr(store, "render_gate", None)
    if gate is None or getattr(store, "render_gate_loop", None) is not loop:
        try:
            limit = int(os.getenv("JINKE_VIDEO_MAX_RENDER", "2") or 2)
        except ValueError:
            limit = 2
        gate = asyncio.Semaphore(max(1, limit))
        store.render_gate = gate
        store.render_gate_loop = loop
    return gate


async def _judge_narration(store: VideoJobs, job: dict[str, Any]) -> list[str] | None:
    """可选 LLM 语义审查（JINKE_VIDEO_JUDGE=1 开启）。任何异常都降级，不阻塞正常制作。"""
    if not judge_enabled():
        return None
    app_state = getattr(store, "app_state", None)
    if app_state is None:
        return None
    try:
        from .narration import _gpt_for
        from .qmd import _provider_call
        provider = _gpt_for(app_state)
        if not getattr(provider, "api_key", None):
            append_event(store, job, "progress", message="语义审查：文本模型未配置，跳过（不影响制作）")
            return None
        schema = {"type": "object", "additionalProperties": False, "required": ["issues"],
                  "properties": {"issues": {"type": "array", "maxItems": 10,
                                            "items": {"type": "string"}}}}
        result = await _provider_call(
            provider,
            system=("你是教学视频讲稿审核员。只报告可定位的学科错误：事实、术语、公式符号、"
                    "计算或前后矛盾。不要审审美、不要改写作风格。没有问题返回空 issues。"),
            user=judge_prompt((job.get("_narration") or {})),
            schema=schema, task="video_judge")
        issues = result.get("issues") if isinstance(result, dict) else None
        if isinstance(issues, list) and all(isinstance(issue, str) for issue in issues):
            return [issue for issue in issues if issue.strip()]
        return []
    except Exception as exc:  # noqa: BLE001 - 审查不可用必须降级，不能挡住视频制作
        append_event(store, job, "progress", message=f"语义审查不可用，已降级为确定性检查：{type(exc).__name__}")
        return None


async def run_job(store: VideoJobs, job: dict[str, Any], media_store) -> None:
    folder = store.directory / job["job_id"]
    target = folder / "teaching-video.mp4"
    kind = job.get("kind") or "lesson_video"
    try:
        if job.get("status") in {"cancelled"} or job.get("cancel_requested"):
            _finalize_cancelled(store, job)
            return
        job["status"] = "running"
        job["started_at"] = job.get("started_at") or datetime.now(timezone.utc).isoformat()
        append_event(store, job, "stage_changed", message="开始制作教学视频")
        store.save(job)

        # 主题视频的 script/tts 节点由 video_authoring.produce 负责；这里只补节点展示
        for name in ("script", "tts"):
            item = node(job, name)
            if item and item.get("status") == "pending":
                skip_node(job, name, "由主题视频制作流程完成")

        # ---- 可选语义审查（默认关闭；关闭时行为与之前完全一致） ----------
        if judge_enabled() and job.get("_narration"):
            begin_node(job, "render")
            store.save(job)
            issues = await _judge_narration(store, job)
            if issues:
                for item in job.get("nodes") or []:
                    if item.get("name") == "render" and item.get("status") == "running":
                        item.update(status="pending")
                fail_node(job, "render", "VIDEO_JUDGE_BLOCKED",
                          "语义审查发现讲稿问题，请先修正后再制作", kind="needs_manual")
                job["error_details"] = {"issues": issues[:10]}
                append_event(store, job, "failed", node_name="render",
                             message="语义审查未通过", data={"issues": issues[:10]})
                store.save(job)
                return
            append_event(store, job, "progress", node_name="render", message="语义审查通过")
            store.save(job)

        # ---- render 节点 -------------------------------------------------
        if stop_reason(job):
            _finalize_cancelled(store, job)
            return
        begin_node(job, "render")
        append_event(store, job, "stage_changed", node_name="render", message="开始合成画面、声音与字幕")
        store.save(job)
        timeout = int(max(60, min(RENDER_CALL_TIMEOUT_SECONDS, remaining_seconds(job))))

        async def compose():
            """优先走独立渲染服务（JINKE_RENDER_SERVICE_URL）；未配置或不可达时回退本机 MCP 渲染。"""
            from .render_client import RenderServiceError, render_via_service, service_url
            manifest_path = (folder / "manifest.json").resolve()
            if service_url():
                try:
                    return await asyncio.to_thread(
                        render_via_service, manifest_path, timeout,
                        lambda: bool(job.get("cancel_requested")))
                except RenderServiceError as exc:
                    if exc.code == "RENDER_CANCELLED":
                        raise AppError(409, "RENDER_CANCELLED", str(exc)) from exc
                    if exc.code == "RENDER_SERVICE_UNAVAILABLE":
                        append_event(store, job, "progress",
                                     message="独立渲染服务不可达，已回退本机渲染")
                    else:
                        raise AppError(503, exc.code, str(exc), exc.details) from exc
            return await asyncio.to_thread(
                call_tool, LESSON_SERVER, "render_lesson_video",
                {"manifest_path": str(manifest_path), "timeout_ms": timeout * 1000},
                timeout=timeout)

        async with _render_gate(store):
            compose_task = asyncio.create_task(compose())
            while not compose_task.done():
                await asyncio.sleep(1.0)
                reason = stop_reason(job)
                if reason:
                    _touch_cancel_flag(store, job)
                    if reason == "timeout":
                        job["error_kind"] = "retryable"
                    break
            result = await compose_task
        if job.get("cancel_requested") or job.get("status") == "cancelled":
            _finalize_cancelled(store, job)
            return
        if stop_reason(job) == "timeout":
            raise AppError(504, "RENDER_TIMEOUT", "视频合成超过任务截止时间；已完成的分段会保留")
        if Path(result.get("output_path", "")).resolve() != target.resolve() or not result.get("has_audio"):
            raise AppError(503, "VIDEO_AUDIO_MISSING", "教学视频没有通过声音检查")
        finish_node(job, "render", artifact={"sentences": result.get("sentences"), "duration_seconds": result.get("duration_seconds"),
                                             "renderer": result.get("renderer"), "segments": len(list(folder.glob("segment-*.mp4")))})
        append_event(store, job, "completed", node_name="render", message="画面、声音与字幕合成完成")
        store.save(job)

        # ---- verify 节点 -------------------------------------------------
        begin_node(job, "verify")
        append_event(store, job, "stage_changed", node_name="verify", message="检查音轨、字幕与时长")
        info = await asyncio.to_thread(probe, target)
        streams = info.get("streams") or []
        if result.get("has_audio") is False or not any(stream.get("codec_type") == "audio" for stream in streams):
            raise AppError(503, "VIDEO_AUDIO_MISSING", "教学视频缺少音轨")
        if not any(stream.get("codec_type") == "video" for stream in streams):
            raise AppError(503, "ARTIFACT_INVALID", "教学视频缺少画面")
        subtitles = folder / "subtitles.srt"
        if not subtitles.is_file() or not subtitles.read_text(encoding="utf-8").strip():
            raise AppError(503, "ARTIFACT_INVALID", "字幕文件缺失；请检查字幕生成")
        subtitle_text = subtitles.read_text(encoding="utf-8")
        subtitle_lines = subtitle_text.count("-->")
        sentences_expected = int(result.get("sentences") or 0)
        if sentences_expected and subtitle_lines != sentences_expected:
            raise AppError(503, "ARTIFACT_INVALID",
                           f"字幕条数（{subtitle_lines}）与讲稿句子数（{sentences_expected}）不一致")
        empty_captions = [line for line in subtitle_text.splitlines()
                          if line.strip() and "-->" not in line and not line.strip().isdigit()
                          and not line.strip()]
        if empty_captions:
            raise AppError(503, "ARTIFACT_INVALID", "字幕存在空行，请检查讲稿字幕文本")
        expected = None
        size = (job.get("request") or {}).get("size")
        if size:
            width, height = (int(value) for value in str(size).split("*"))
            video = next((stream for stream in streams if stream["codec_type"] == "video"), {})
            expected = (width, height)
            if (video.get("width"), video.get("height")) != expected:
                raise AppError(503, "ARTIFACT_INVALID", f"视频分辨率与请求不一致（期望 {size}）")
        finish_node(job, "verify", artifact={"duration_seconds": round(float(info["format"]["duration"]), 3),
                                             "has_audio": True,
                                             "subtitle_lines": subtitle_lines,
                                             "sentences": sentences_expected,
                                             "clips": len(result.get("clips") or []),
                                             "resolution": f"{expected[0]}*{expected[1]}" if expected else None})
        append_event(store, job, "completed", node_name="verify", message="音轨、字幕与时长检查通过")
        store.save(job)

        # ---- publish 节点 ------------------------------------------------
        begin_node(job, "publish")
        append_event(store, job, "stage_changed", node_name="publish", message="保存成品并写入媒体库")
        payload = await asyncio.to_thread(target.read_bytes)
        saved = await asyncio.to_thread(
            media_store.save, payload, suffix=".mp4",
            meta={"source_document_id": job.get("source_document_id"),
                  "kind": "on-demand-teaching-video" if kind in {"on_demand", "on-demand"} else "teaching-video",
                  "narration_id": job.get("narration_id"), "model": "narrated-slides",
                  "duration_seconds": result["duration_seconds"], "has_audio": True,
                  "has_subtitles": True, "trace_id": job.get("trace_id")})
        url = (media_store.url(saved["digest"], job["source_document_id"])
               if job.get("source_document_id") else f"/api/v1/teaching-video-jobs/{job['job_id']}/media")
        # 片段也进入媒体层：课件块只认 media_digest，这样片段能像整段视频一样插入课件
        clips = result.get("clips") or []
        for clip in clips:
            clip_path = folder / str(clip.get("path") or "")
            if not clip_path.is_file():
                continue
            clip_saved = await asyncio.to_thread(
                media_store.save, clip_path.read_bytes(), suffix=".mp4",
                meta={"source_document_id": job.get("source_document_id"),
                      "kind": "teaching-video-clip", "job_id": job["job_id"],
                      "clip_index": clip.get("index"), "scene_id": clip.get("scene_id"),
                      "trace_id": job.get("trace_id")})
            clip.update(digest=clip_saved["digest"], bytes=clip_saved.get("bytes"),
                        url=(media_store.url(clip_saved["digest"], job["source_document_id"])
                             if job.get("source_document_id")
                             else f"/api/v1/teaching-video-jobs/{job['job_id']}/clips/{clip['index']}"))
        if clips:
            write_json(folder / "clips.json", {"clips": clips})
        finish_node(job, "publish", artifact={"digest": saved["digest"], "bytes": saved.get("bytes"),
                                              "clips": len(clips)})
        job.update(status="succeeded", error=None, error_code=None, error_kind=None, error_details=None,
                   result={**saved, "url": url, "duration_seconds": result["duration_seconds"],
                           "has_audio": True, "has_subtitles": True,
                           "execution_transport": transport(),
                           "renderer": result.get("renderer"),
                           "clips": clips or result.get("clips") or [],
                           "quality": {"subtitle_lines": subtitle_lines, "sentences": sentences_expected}},
                   progress={"stage": "教学视频制作完成", "done": 1, "total": 1})
        append_event(store, job, "completed", message="教学视频制作完成",
                     data={"digest": saved["digest"], "duration_seconds": result["duration_seconds"]})
    except AppError as exc:
        if job.get("cancel_requested") or exc.code in {"VIDEO_CANCELLED", "RENDER_CANCELLED"}:
            _finalize_cancelled(store, job)
            return
        if stop_reason(job) == "timeout":
            job["error_kind"] = "retryable"
            exc = AppError(504, "RENDER_TIMEOUT", "视频合成超过任务截止时间；已完成的分段会保留")
        if exc.code == "RENDER_TIMEOUT":
            job["error_kind"] = "retryable"
        active = node_summary(job)["active"] or "render"
        fail_node(job, active, exc.code, str(exc), kind=job.get("error_kind") or error_kind_for(exc.code, str(exc)))
        append_event(store, job, "failed", node_name=active, message=str(exc)[:300],
                     data={"code": exc.code, "kind": job.get("error_kind")})
    except Exception as exc:  # noqa: BLE001 - 任何异常都要落成可读失败
        if job.get("cancel_requested"):
            _finalize_cancelled(store, job)
            return
        record_failure(job, exc, folder)
        active = node_summary(job)["active"] or "render"
        code = job.get("error_code") or "VIDEO_RENDER_FAILED"
        kind = error_kind_for(code, str(exc))
        if kind == "retryable" and "VIDEO_SCRIPT_INVALID" in str(code):
            kind = "permanent"
        fail_node(job, active, code, job.get("error") or str(exc), kind=kind)
        append_event(store, job, "failed", node_name=active, message=(job.get("error") or str(exc))[:300],
                     data={"code": code, "kind": kind})
    finally:
        store.save(job)


# ---------------------------------------------------------------- 取消 / 重试

@router.get("/teaching-video-jobs/{job_id}/stream")
async def job_stream(job_id: str, request: Request,
                     actor=Depends(require_roles("teacher", "admin"))):
    """SSE：增量推送任务事件；断线可带 last_event_id 重连（或改用 /events?after=）。"""
    store = jobs(request)
    job = store.owned(job_id, actor)
    after = 0
    try:
        after = max(0, int(request.headers.get("last-event-id") or request.query_params.get("after") or 0))
    except ValueError:
        after = 0

    async def generate():
        cursor = after
        deadline = time.monotonic() + 300
        while True:
            events = read_events(store, job_id, after=cursor)
            for event in events:
                cursor = int(event.get("seq") or cursor)
                payload = json.dumps(event, ensure_ascii=False)
                yield f"id: {cursor}\nevent: {event.get('type') or 'message'}\ndata: {payload}\n\n"
            current = store.items.get(job_id) or job
            if not events and current.get("status") in {"succeeded", "failed", "cancelled"}:
                yield f"event: end\ndata: {json.dumps({'status': current.get('status')}, ensure_ascii=False)}\n\n"
                return
            if time.monotonic() > deadline:
                yield "event: end\ndata: {\"status\": \"timeout\"}\n\n"
                return
            await asyncio.sleep(1.0)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


class VideoExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pptx", "bundle"] = "pptx"


@router.post("/teaching-video-jobs/{job_id}/export")
def export_job(job_id: str, body: VideoExportRequest, request: Request,
               actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    """导出成品：PPTX（图片版）或离线包（mp4+srt+片段+逐屏画面+index.html）。"""
    from .video_exports import build_export
    store = jobs(request)
    job = store.owned(job_id, actor)
    if job.get("status") != "succeeded":
        raise AppError(409, "VIDEO_EXPORT_NOT_READY", "视频尚未制作完成，暂时不能导出")
    db.commit()
    folder = store.directory / job_id
    try:
        artifact = build_export(body.kind, folder, job)
    except FileNotFoundError as exc:
        raise AppError(409, "VIDEO_EXPORT_NO_MANIFEST", "缺少讲稿清单，无法导出") from exc
    except ValueError as exc:
        raise AppError(422, "VIDEO_EXPORT_KIND_INVALID", "不支持的导出格式") from exc
    exports = job.setdefault("exports", {})
    exports[body.kind] = {key: artifact[key] for key in ("kind", "filename", "bytes")}
    append_event(store, job, "completed", message=f"已导出{ 'PPTX' if body.kind == 'pptx' else '离线包' }",
                 data={"kind": body.kind, "bytes": artifact["bytes"]})
    store.save(job)
    return {**exports[body.kind],
            "download_url": f"/api/v1/teaching-video-jobs/{job_id}/exports/{body.kind}"}


@router.get("/teaching-video-jobs/{job_id}/exports/{kind}")
def download_export(job_id: str, kind: str, request: Request,
                    actor=Depends(require_roles("teacher", "admin"))):
    store = jobs(request)
    job = store.owned(job_id, actor)
    artifact = (job.get("exports") or {}).get(kind)
    if not artifact:
        raise AppError(404, "VIDEO_EXPORT_NOT_FOUND", "请先导出该格式")
    folder = (store.directory / job_id).resolve()
    path = (folder / "exports" / str(artifact.get("filename") or "")).resolve()
    if not path.is_file() or not path.is_relative_to(folder):
        raise AppError(404, "VIDEO_EXPORT_NOT_FOUND", "导出文件不存在")
    media = ("application/vnd.openxmlformats-officedocument.presentationml.presentation"
             if kind == "pptx" else "application/zip")
    return FileResponse(path, media_type=media, filename=str(artifact.get("filename") or path.name),
                        headers={"Cache-Control": "private, max-age=600"})


@router.get("/teaching-video-jobs/{job_id}/report")
def job_report(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    """视频质量报告：版本、节点耗时、可信校验、片段与失败信息。"""
    store = jobs(request)
    job = store.owned(job_id, actor)
    result = job.get("result") or {}
    nodes = [{key: item.get(key) for key in ("name", "label", "status", "attempts", "duration_ms", "artifact")}
             for item in job.get("nodes") or []]
    return {"job_id": job_id, "status": job.get("status"), "trace_id": job.get("trace_id"),
            "versions": job.get("versions"), "created_at": job.get("created_at"),
            "finished_at": job.get("finished_at"), "deadline_at": job.get("deadline_at"),
            "nodes": nodes, "node_summary": node_summary(job),
            "quality": result.get("quality"), "clips": result.get("clips") or [],
            "duration_seconds": result.get("duration_seconds"), "error": job.get("error"),
            "error_code": job.get("error_code"), "error_kind": job.get("error_kind"),
            "events": read_events(store, job_id, after=max(0, int(job.get("event_seq", 0)) - 20), limit=20)}


@router.get("/teaching-video-jobs/{job_id}/clips/{index}")
def job_clip(job_id: str, index: int, request: Request,
             actor=Depends(require_roles("teacher", "admin"))):
    """下载按场景切好的片段（可插入课件；P1 片段化）。"""
    store = jobs(request)
    job = store.owned(job_id, actor)
    clips = ((job.get("result") or {}).get("clips")) or []
    clip = next((item for item in clips if int(item.get("index") or 0) == int(index)), None)
    if not clip:
        raise AppError(404, "VIDEO_CLIP_NOT_FOUND", "该视频没有这个片段")
    folder = (store.directory / job_id).resolve()
    path = (folder / str(clip.get("path") or "")).resolve()
    if not path.is_file() or not path.is_relative_to(folder):
        raise AppError(404, "VIDEO_CLIP_NOT_FOUND", "片段文件不存在")
    return FileResponse(path, media_type="video/mp4", filename=f"clip-{index:02d}.mp4",
                        headers={"Cache-Control": "private, max-age=3600"})


@router.post("/teaching-video-jobs/{job_id}/cancel")
def cancel(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    """教师停止视频制作：立即落终态；渲染进程在下一个分段边界停下。"""
    store = jobs(request)
    with store.lock:
        job = store.owned(job_id, actor)
        if store.repository is not None:
            db.commit()
            return public_job(store, store.repository.control(job_id, 'cancel'))
        if job.get("status") in {"succeeded", "failed", "cancelled"}:
            return public_job(store, job)
        job["cancel_requested"] = True
        _touch_cancel_flag(store, job)
        _finalize_cancelled(store, job)
        return public_job(store, job)


@router.post("/teaching-video-jobs/{job_id}/retry")
def retry(job_id: str, request: Request, background_tasks: BackgroundTasks,
          actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    """从失败节点继续：保留已完成节点与分段，只重跑未完成部分。"""
    store = jobs(request)
    from .budget import paid_submission, assert_paid_capacity, record_paid_attempt
    with paid_submission(request), store.lock:
        job = store.owned(job_id, actor)
        if not can_retry(job):
            raise AppError(409, "VIDEO_RETRY_NOT_ALLOWED", "当前状态不能重试；请重新制作或检查输入内容")
        if job.get('execution_unconfirmed'):
            raise AppError(409, 'GENERATION_EXECUTION_UNCONFIRMED', '请维护者确认旧执行器及子进程已停止后，再解锁重试；成果已保留')
        if job.get('kind') == 'remote_video' and not (job.get('remote') or {}).get('task_id'):
            raise AppError(409, 'REMOTE_STATE_UNKNOWN', '没有已确认的远程任务号，请先核对供应商任务；不会自动重新提交')
        db.commit()
        assert_paid_capacity(request, action="视频重试")
        reset_for_retry(job)
        record_paid_attempt(job)
        folder = store.directory / job_id
        # 终稿缓存失效，但分段保留：重跑只做汇总/校验，必要时补缺失分段
        for name in ("render-result.json", "teaching-video.mp4", "render-cancel.flag"):
            try:
                (folder / name).unlink()
            except OSError:
                pass
        append_event(store, job, "stage_changed", message=f"教师重试（第 {job.get('retry_count', 0)} 次）")
        store.save(job)
    dispatch(request, background_tasks, store, job)
    return public_job(store, job)


def dispatch(request, background_tasks, store, job):
    if store.repository is not None:
        store.save(job)  # Persist final prepared nodes before exposing the queue entry.
        store.repository.enqueue(job['job_id'])
    elif job.get('kind') == 'remote_video':
        from .remote_video import run_job as run_remote
        background_tasks.add_task(run_remote, store, job, request.app)
    elif job.get('kind') in {'on-demand', 'on_demand'}:
        from .video_authoring import produce
        background_tasks.add_task(produce, request, store, job)
    else:
        background_tasks.add_task(run_job, store, job, request.app.state.media_store)
