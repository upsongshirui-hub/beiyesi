"""远程 AI 视频任务（百炼 Wan）：提交 → 轮询 → 下载 → 归一 → 入库。

对齐《视频制作-核心分支流程优化方案》的 P1：
- 任务对象化：`task_id` 写入 job（`remote` 字段），重启后按任务号续查；
- **绝不重复提交**：提交前用 request_key 幂等，journal 由 MCP 层独占创建；
- 状态不明 → `needs_manual`（REMOTE_STATE_UNKNOWN），不自动重放；
- 取消只停轮询，并明确提示"外部任务可能仍在运行"。
"""
from __future__ import annotations

import asyncio
import hashlib
import os
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from .core import AppError, get_db, require_roles
from .generation_recovery import record_failure
from .mcp_client import call_tool
from .teaching_video import jobs, public_job
from .video import VIDEO_SERVER, _download, _normalize_video
from .video_pipeline import (append_event, begin_node, build_job, fail_node, finish_node,
                             node_summary, remaining_seconds, set_node_progress, skip_node,
                             stop_reason)

router = APIRouter(tags=["教学视频"])

SUBMIT_TIMEOUT = 240
POLL_TIMEOUT = 90
DEFAULT_POLL_SECONDS = float(os.getenv("JINKE_REMOTE_POLL_SECONDS", "8") or 8)


class RemoteVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["knowledge", "direction"] = Field(default="knowledge")
    direction: str | None = Field(default=None, max_length=1200)
    prompt: str | None = Field(default=None, max_length=1200)
    section_block_id: str | None = Field(default=None, max_length=120)
    size: str | None = Field(default=None, max_length=32)


def _request_key(prompt: str, size: str | None, model: str | None, source_id: str) -> str:
    payload = [prompt, size or "", model or "", source_id]
    return hashlib.sha256("|".join(payload).encode()).hexdigest()[:48]


def _find(store, key: str) -> dict[str, Any] | None:
    for job in store.items.values():
        remote = job.get("remote") or {}
        if remote.get("request_key") == key:
            return job
    return None


def _finish_cancelled(store, job: dict[str, Any]) -> None:
    for item in job.get("nodes") or []:
        if item.get("status") == "running":
            item.update(status="pending", error={"code": "VIDEO_CANCELLED", "kind": "permanent"})
    job.update(status="cancelled", error=None, error_code="VIDEO_CANCELLED", error_kind="permanent",
               error_details={"hint": "外部视频任务可能仍在运行；平台只停止等待，不会重复提交"},
               progress={"stage": "已停止", "done": 0, "total": 1})
    append_event(store, job, "cancelled",
                 message="教师停止远程视频；外部任务可能仍在运行，平台已停止轮询")
    store.save(job)


async def run_job(store, job: dict[str, Any], app) -> None:
    media_store = app.state.media_store
    settings = getattr(app.state, "settings", None)
    folder = store.directory / job["job_id"]
    folder.mkdir(parents=True, exist_ok=True)
    remote = job.setdefault("remote", {})
    try:
        if job.get("cancel_requested"):
            _finish_cancelled(store, job)
            return
        job["status"] = "running"
        append_event(store, job, "stage_changed", message="开始远程视频任务")
        store.save(job)

        # ---- submit：只提交一次；已有 task_id 时绝不重提 ---------------------
        if remote.get("task_id"):
            skip_node(job, "submit", "按已有任务号续查，不重新提交")
            append_event(store, job, "stage_changed", node_name="submit",
                         message="沿用已有远程任务号，跳过提交")
        else:
            begin_node(job, "submit")
            append_event(store, job, "stage_changed", node_name="submit", message="提交远程视频任务")
            store.save(job)
            args: dict[str, Any] = {"prompt": job["prompt"], "wait": False,
                                    "request_key": remote["request_key"],
                                    "source_document_id": job.get("source_document_id") or ""}
            if job.get("size"):
                args["size"] = job["size"]
            if job.get("model"):
                args["model"] = job["model"]
            submitted = await asyncio.to_thread(call_tool, VIDEO_SERVER, "generate_video", args,
                                                timeout=SUBMIT_TIMEOUT)
            task_id = str(submitted.get("task_id") or "").strip()
            if not task_id:
                raise AppError(503, "REMOTE_NO_TASK", "远程视频没有返回任务号；平台不会自动重复提交")
            remote.update(task_id=task_id, journal=submitted.get("journal"),
                          request_key=remote["request_key"], provider="bailian",
                          submitted_at=job.get("updated_at"))
            finish_node(job, "submit", artifact={"task_id": task_id, "journal": submitted.get("journal")})
            append_event(store, job, "completed", node_name="submit",
                         message="远程任务已提交，按任务号等待结果", data={"task_id": task_id})
            store.save(job)

        # ---- poll：按 task_id 续查（崩溃恢复也走这里，不重新提交） ---------
        task_id = remote["task_id"]
        begin_node(job, "poll")
        append_event(store, job, "stage_changed", node_name="poll", message="等待远程视频完成")
        store.save(job)
        video_url = None
        status = ""
        while True:
            reason = stop_reason(job)
            if reason == "cancelled":
                _finish_cancelled(store, job)
                return
            if reason == "timeout":
                raise AppError(504, "REMOTE_POLL_TIMEOUT", "等待远程视频超过任务截止时间；重新进入会按任务号续查")
            poll = await asyncio.to_thread(call_tool, VIDEO_SERVER, "video_status",
                                           {"task_id": task_id}, timeout=POLL_TIMEOUT)
            status = str(poll.get("task_status") or "").upper()
            set_node_progress(job, "poll", 0, 1, stage=f"远程视频状态：{status or '等待中'}")
            store.save(job)
            if status == "SUCCEEDED":
                video_url = poll.get("video_url")
                if not video_url:
                    raise AppError(503, "REMOTE_NO_URL", "远程任务已完成但没有返回视频地址")
                break
            if status in {"FAILED", "CANCELED"}:
                raise AppError(503, "REMOTE_FAILED", f"远程视频任务未完成（{status}）",
                               {"task_id": task_id, "status": status})
            if status in {"UNKNOWN"}:
                raise AppError(409, "REMOTE_STATE_UNKNOWN",
                               "远程任务状态不明，需人工核对后再继续",
                               {"task_id": task_id, "journal": remote.get("journal")})
            await asyncio.sleep(max(0.0, DEFAULT_POLL_SECONDS))
        finish_node(job, "poll", artifact={"task_id": task_id, "status": status})
        append_event(store, job, "completed", node_name="poll", message="远程视频已完成")

        # ---- download / normalize / publish ------------------------------
        begin_node(job, "download")
        append_event(store, job, "stage_changed", node_name="download", message="下载远程视频")
        payload = await asyncio.to_thread(_download, video_url)
        finish_node(job, "download", artifact={"bytes": len(payload)})

        if job.get("size"):
            begin_node(job, "normalize")
            append_event(store, job, "stage_changed", node_name="normalize", message="统一分辨率与封装")
            payload = await asyncio.to_thread(_normalize_video, payload, job["size"])
            finish_node(job, "normalize", artifact={"bytes": len(payload), "size": job["size"]})
        else:
            skip_node(job, "normalize", "教师未指定分辨率")

        begin_node(job, "publish")
        append_event(store, job, "stage_changed", node_name="publish", message="保存成品并写入媒体库")
        saved = await asyncio.to_thread(
            media_store.save, payload, suffix=".mp4",
            meta={"source_document_id": job.get("source_document_id"),
                  "kind": "generated-video", "model": job.get("model"),
                  "task_id": task_id, "trace_id": job.get("trace_id")})
        url = (media_store.url(saved["digest"], job["source_document_id"])
               if job.get("source_document_id") else f"/api/v1/remote-video-jobs/{job['job_id']}/media")
        finish_node(job, "publish", artifact={"digest": saved["digest"], "bytes": saved.get("bytes")})
        job.update(status="succeeded", error=None, error_code=None, error_kind=None, error_details=None,
                   result={**saved, "url": url, "task_id": task_id, "prompt": job["prompt"][:500],
                           "transport": "remote"},
                   progress={"stage": "远程视频制作完成", "done": 1, "total": 1})
        append_event(store, job, "completed", message="远程视频制作完成",
                     data={"digest": saved["digest"], "task_id": task_id})
    except AppError as exc:
        if job.get("cancel_requested") or exc.code == "VIDEO_CANCELLED":
            _finish_cancelled(store, job)
            return
        active = node_summary(job)["active"] or "poll"
        if exc.code in {"REMOTE_STATE_UNKNOWN"}:
            kind = "needs_manual"
        elif exc.code in {"REMOTE_POLL_TIMEOUT", "MCP_CALL_TIMEOUT"}:
            kind = "retryable"
        else:
            kind = "permanent"
        fail_node(job, active, exc.code, str(exc), kind=kind)
        append_event(store, job, "failed", node_name=active, message=str(exc)[:300],
                     data={"code": exc.code, "kind": kind})
    except Exception as exc:  # noqa: BLE001 - 远程异常必须落成可读失败
        if job.get("cancel_requested"):
            _finish_cancelled(store, job)
            return
        record_failure(job, exc, folder)
        text = str(exc)
        code = job.get("error_code") or "REMOTE_VIDEO_FAILED"
        if "状态不确定" in text or "禁止自动重复提交" in text:
            code, kind = "REMOTE_STATE_UNKNOWN", "needs_manual"
        elif "超时" in text or "timeout" in text.lower():
            kind = "retryable"
        else:
            kind = "permanent"
        active = node_summary(job)["active"] or "poll"
        fail_node(job, active, code, job.get("error") or text, kind=kind)
        append_event(store, job, "failed", node_name=active, message=(job.get("error") or text)[:300],
                     data={"code": code, "kind": kind})
    finally:
        store.save(job)


@router.post("/source-documents/{source_id}/remote-video-jobs", status_code=202)
async def create_job(source_id: str, body: RemoteVideoRequest, request: Request,
                     background_tasks: BackgroundTasks,
                     actor=Depends(require_roles("teacher", "admin")), db=Depends(get_db)):
    """教师按需生成远程视频：返回 202 + job，断线后可查询/续查。"""
    from .video_api import _compose_prompt, _plan_direction, _source, VideoRequest
    item = _source(request, source_id, actor)
    settings = request.app.state.settings
    db.commit()  # 远程规划/生成不能占着鉴权写锁
    from .budget import assert_paid_capacity, paid_submission, record_paid_attempt
    # Admit by the unplanned request before invoking the paid direction model.
    # Save a prepared task now; the worker sees it only after planning succeeds.
    import json
    base = _compose_prompt(item, VideoRequest(mode=body.mode, prompt=body.prompt,
                                              section_block_id=body.section_block_id))
    admission_key = hashlib.sha256(json.dumps(
        [actor.tenant_id, actor.id, source_id, item.get('head_revision_id'), base,
         body.model_dump(), settings.video_model, body.size or getattr(settings, 'video_size', None)],
        sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:48]
    store = jobs(request)
    with paid_submission(request), store.lock:
        existing = next((job for job in store.items.values()
                         if job.get("owner_id") == actor.id and job.get('tenant_id') == actor.tenant_id
                         and (job.get("admission_key") == admission_key or
                              job.get('kind') == 'remote_video' and job.get('source_document_id') == source_id
                              and not job.get('admission_key')
                              and job.get('request') == body.model_dump()
                              and job.get('model') == getattr(settings, 'video_model', None))), None)
        preparation_retry = bool(existing and existing.get('preparation_failed')
                                 and not (existing.get('remote') or {}).get('task_id'))
        if existing and not preparation_retry:
            return public_job(store, existing)
        assert_paid_capacity(request, action="视频生成")
        size = body.size or getattr(settings, "video_size", None)
        model = getattr(settings, "video_model", None)
        direction = (body.direction or body.prompt or "").strip()
        if body.mode == 'direction' and not direction:
            raise AppError(422, "VIDEO_DIRECTION_REQUIRED", "「补充制作方向」需要先写一句方向")
        if preparation_retry:
            from .video_pipeline import reset_for_retry
            job = existing
            reset_for_retry(job)
            job['preparation_failed'] = False
        else:
            job = build_job(job_id="vjob_" + admission_key[:24], kind="remote_video",
                        tenant_id=actor.tenant_id, owner_id=actor.id,
                        source_document_id=source_id, prompt=base, size=size, model=model,
                        request=body.model_dump(), idempotency_key=admission_key,
                        admission_key=admission_key,
                        remote={"provider": "bailian", "task_id": None, "journal": None},
                        progress={"stage": "准备提交远程视频", "done": 0, "total": 1})
        record_paid_attempt(job)
        store.save(job)
    try:
        prompt = base
        if body.mode == "direction" or (body.direction or "").strip():
            direction = (body.direction or body.prompt or "").strip()
            if not direction:
                raise AppError(422, "VIDEO_DIRECTION_REQUIRED", "「补充制作方向」需要先写一句方向")
            plan = await _plan_direction(request, item, direction, base)
            prompt = plan["description"]
        job["prompt"] = prompt
        job["remote"]["request_key"] = _request_key(prompt, size, model, source_id)
        store.save(job)
        append_event(store, job, "stage_changed", message="远程视频任务已创建")
    except BaseException:
        job["status"] = "failed"
        job['preparation_failed'] = True  # No remote video submission was dispatched.
        store.save(job)
        raise
    from .teaching_video import dispatch
    dispatch(request, background_tasks, store, job)
    return public_job(store, job)


@router.get("/remote-video-jobs/{job_id}")
def read_job(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    store = jobs(request)
    return public_job(store, store.owned(job_id, actor))


@router.get("/source-documents/{source_id}/remote-video-jobs")
def list_jobs(source_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    from .video_api import _source
    _source(request, source_id, actor)
    store = jobs(request)
    with store.lock:
        items = [public_job(store, job) for job in store.items.values()
                 if job.get("kind") == "remote_video"
                 and job.get("source_document_id") == source_id
                 and job.get("owner_id") == actor.id and job.get("tenant_id") == actor.tenant_id]
    return {"items": sorted(items, key=lambda item: item.get("created_at") or "")}


@router.get("/remote-video-jobs/{job_id}/media")
def media(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    from fastapi.responses import FileResponse
    store = jobs(request)
    job = store.owned(job_id, actor)
    if job.get("status") != "succeeded" or not job.get("result"):
        raise AppError(404, "VIDEO_NOT_READY", "视频尚未制作完成")
    path, mime = request.app.state.media_store.resolve(job["result"]["digest"])
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})
