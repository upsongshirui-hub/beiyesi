"""Deterministic failure diagnosis and bounded recovery; never asks an LLM to repair the host."""
from __future__ import annotations

import asyncio
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path


def safe_message(value) -> str:
    message = str(value or "未知错误")
    message = re.sub(r"(?i)(?:sk-[a-z0-9_-]+|bearer\s+\S+)", "[已隐藏凭据]", message)
    message = re.sub(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+", r"\1[已隐藏]", message)
    message = re.sub(r"https?://[^\s]+", "[服务地址]", message)
    return message[:500]


def diagnose(exc, stage: str, folder: Path | None = None) -> dict:
    message = safe_message(getattr(exc, "message", str(exc)))
    code = getattr(exc, "code", "GENERATION_FAILED")
    lower = message.lower()
    action = "已保留完成内容，可根据此原因调整后继续。"
    if any(word in lower for word in ("insufficient balance", "insufficientbalance", "余额不足", "arrearage")):
        code = "MODEL_INSUFFICIENT_BALANCE"
        action = "本次调用所用模型账号返回余额不足，请核对该账号的计费状态；充值后可继续，历史失败不代表当前余额。"
    elif any(word in lower for word in ("invalidapikey", "unauthorized", "authentication", "credential", "accessdenied")):
        code = "MODEL_AUTH_FAILED"
        action = "检查 DSH／百炼当前使用的账号、模型权限与地区配置。"
    elif "rate" in lower and "limit" in lower or "throttl" in lower:
        code = "MODEL_RATE_LIMITED"
        action = "模型限流；平台已进行有界重试，稍后可继续未完成步骤。"
    elif isinstance(exc, PermissionError):
        code = "STORAGE_PERMISSION_DENIED"
        action = "输出目录无法写入，请检查目录权限或文件占用；已有文件保留。"
    elif isinstance(exc, OSError):
        code = "LOCAL_RUNTIME_ERROR"
        action = "本地工具或文件读写失败，平台已检查运行环境；修复后从保留文件继续。"
    checks = {"node_available": bool(shutil.which("node"))}
    if folder is not None:
        checks.update(output_directory_exists=folder.is_dir(), output_directory_writable=os.access(folder, os.W_OK),
                      script_saved=(folder / "script.json").is_file(), manifest_saved=(folder / "manifest.json").is_file())
    if "合成" in stage or "视频" in stage:
        from .teaching_video_render import executable
        checks.update(ffmpeg_available=bool(executable("ffmpeg")), ffprobe_available=bool(executable("ffprobe")))
    details = getattr(exc, "details", None)
    validation_errors = [safe_message(value) for value in details.get("errors", [])[:10]
                         if isinstance(value, str)] if isinstance(details, dict) and isinstance(details.get("errors"), list) else []
    diagnostic = {"code": code, "stage": stage, "reason": message, "kind": type(exc).__name__,
                  "action": action, "checks": checks, "at": datetime.now(timezone.utc).isoformat()}
    if validation_errors:
        diagnostic["errors"] = validation_errors
    if isinstance(details, dict) and isinstance(details.get("diagnostics"), list):
        diagnostic["diagnostics"] = [safe_message(value) for value in details["diagnostics"][:18]]
    return diagnostic


def record_failure(job, exc, folder=None):
    stage = (job.get("progress") or {}).get("stage") or job.get("stage_label") or job.get("stage") or "制作"
    detail = diagnose(exc, stage, folder)
    job.update(status="failed", error_code=detail["code"], error_details=detail,
               error=f"{stage}失败：{detail['reason']} {detail['action']}",
               recovery_exhausted=bool(job.get("recovery_attempts")))


async def local_step(operation, *, job, save, folder):
    """Retry only local composition, which has no paid remote video submission."""
    for attempt in range(2):
        try:
            return await operation()
        except Exception as exc:
            detail = diagnose(exc, "合成画面、声音和字幕", folder)
            transient = isinstance(exc, (OSError, TimeoutError, ConnectionError)) or getattr(exc, "code", "") in {
                "DSH_TIMEOUT", "MODEL_TIMEOUT", "VIDEO_RENDER_TIMEOUT", "VIDEO_RENDER_IO"}
            events = job.setdefault("recovery_attempts", [])
            events.append({**detail, "attempt": attempt + 1,
                           "action_taken": "复用已有配音和画面，重新执行本地合成" if transient and attempt == 0 else "保留检查点并输出原因"})
            save(job)
            if not transient or attempt:
                raise
            await asyncio.sleep(1)


async def resume_interrupted(app):
    """Recover frozen text work and fully voiced local renders once.

    Opaque remote media submissions are never replayed. Version and account
    checks precede scheduling; a second crash leaves a specific terminal reason.
    """
    from types import SimpleNamespace
    from sqlalchemy import select
    from .models import TenantMember
    from .qmd import GenerationJobRequest, _run_generation_guarded, _utc_iso
    from .teaching_video import jobs, run_job

    request = SimpleNamespace(app=app)
    app.state.recovery_workers = set()
    from .site_archive import control_root
    if control_root(app.state.settings) is not None:
        # Preserve interrupted history; restoring a backup never authorizes
        # replaying a paid text, speech or video request.
        return

    def allowed(job):
        with app.state.session_factory() as db:
            actor = db.scalar(select(TenantMember).where(TenantMember.id == job.get("owner_id"),
                TenantMember.tenant_id == job.get("tenant_id"), TenantMember.status == "active"))
            return bool(actor and actor.role in {"teacher", "admin"} and actor.user.status == "active")

    def schedule(coroutine):
        task = asyncio.create_task(coroutine)
        app.state.recovery_workers.add(task)
        task.add_done_callback(app.state.recovery_workers.discard)

    store = app.state.qmd_store
    # 先把“没有心跳的 queued/running”收成可重试的 failed，避免重启后旧任务继续占住教材。
    store.reap_stale_jobs()
    for job in list(store._jobs.values()):
        if job.get("status") != "interrupted" or job.get("error_code") != "WORKER_RESTARTED":
            continue
        if job.get("cancel_requested"):
            continue
        if not job.get("recovery_request"):
            # 崩溃窗口/老数据：没有恢复请求就无法自动续跑，明确落终态而不是静默挂着。
            store.update_job(job["job_id"], status="failed", error_code="GENERATION_RECOVERY_UNAVAILABLE",
                error_message="任务缺少可续跑的恢复信息，已保留检查点；请重新发起生成（会复用已完成批次）。",
                completed_at=_utc_iso(), resumable=False)
            continue
        if job.get("automatic_resumes", 0) >= 1:
            store.update_job(job["job_id"], status="failed", error_code="GENERATION_RECOVERY_EXHAUSTED",
                error_message="自动续跑再次中断；已保留检查点，请检查服务重启原因后手动继续。",
                completed_at=_utc_iso(), recovery_exhausted=True)
            continue
        try:
            item = store.get(job["source_document_id"])
            if item.get("head_revision_id") != job.get("input_revision_id"):
                store.update_job(job["job_id"], status="failed", error_code="REVISION_CONFLICT",
                    error_message="课件版本已变化，平台保留历史任务并停止自动续跑，避免覆盖新编辑",
                    completed_at=_utc_iso())
                continue
            body = GenerationJobRequest.model_validate(job["recovery_request"])
            if not allowed(job):
                continue
        except Exception as exc:
            detail = diagnose(exc, "检查课件续跑条件", store.storage_dir)
            store.update_job(job["job_id"], status="failed", error_code=detail["code"],
                             error_details=detail, error_message=detail["reason"],
                             completed_at=_utc_iso())
            continue
        store.update_job(job["job_id"], status="queued", error_message=None, error_code=None,
                         automatic_resumes=1, recovery_exhausted=False)
        schedule(_run_generation_guarded(job, body, request, store))

    # Dedicated workers own all durable Word/video jobs. A web restart must
    # neither mark them interrupted nor schedule another paid execution.
    if getattr(app.state, 'generation_repository', None) is not None:
        return
    video_store = jobs(request)
    from .video_pipeline import append_event, mark_worker_restarted
    for job in list(video_store.items.values()):
        if job.get("status") != "failed" or job.get("error_code") != "WORKER_RESTARTED":
            continue
        if job.get("cancel_requested"):
            job.update(status="cancelled", error=None, error_code="VIDEO_CANCELLED", error_kind="permanent",
                       progress={"stage": "已停止", "done": 0, "total": 1})
            video_store.save(job)
            continue
        if int(job.get("automatic_resumes") or 0) >= 1:
            job.update(error_kind="permanent", recovery_exhausted=True)
            append_event(video_store, job, "failed", message="自动续跑已用尽，请检查服务重启原因后手动重试")
            video_store.save(job)
            continue
        if job.get("kind") == "remote_video":
            if int(job.get("automatic_resumes") or 0) >= 1:
                job.update(status="failed", error_code="REMOTE_RECOVERY_EXHAUSTED", error_kind="permanent",
                           recovery_exhausted=True)
                append_event(video_store, job, "failed",
                             message="远程视频恢复次数已用尽，请核对远程任务后手动继续")
                video_store.save(job)
                continue
            if not allowed(job):
                continue
            remote = job.get("remote") or {}
            if not remote.get("task_id"):
                job.update(status="failed", error_code="REMOTE_STATE_UNKNOWN", error_kind="needs_manual",
                           error="提交状态不确定：请核对远程任务后再继续，平台不会自动重提")
                append_event(video_store, job, "failed",
                             message="服务重启时远程任务号未知；已标记为需人工确认")
                video_store.save(job)
                continue
            for item in job.get("nodes") or []:
                if item.get("status") in {"running", "failed"}:
                    item.update(status="pending", error=None)
            job.update(status="queued", error=None, error_code=None, error_kind=None,
                       automatic_resumes=int(job.get("automatic_resumes") or 0) + 1,
                       progress={"stage": "服务重启后按任务号续查", "done": 0, "total": 1})
            append_event(video_store, job, "stage_changed",
                         message="服务重启后恢复远程视频：按已有任务号续查，不重新提交")
            video_store.save(job)
            from .remote_video import run_job as run_remote_job
            schedule(run_remote_job(video_store, job, app))
            continue
        folder = video_store.directory / job["job_id"]
        manifest = folder / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            import json as _json
            from pathlib import Path as _Path
            import re as _re
            data = _json.loads(manifest.read_text(encoding="utf-8"))
            audio_dir = _Path(str(data["audio_dir"]))
            if not audio_dir.is_absolute():
                audio_dir = (folder / audio_dir).resolve()
            sentences = [sentence for scene in data["narration"]["scenes"] for sentence in scene["sentences"]]
            complete = bool(sentences) and all(
                _re.fullmatch(r"[a-f0-9]{64}", sentence.get("audio_hash", ""))
                and (audio_dir / f"{sentence['audio_hash']}.mp3").is_file() for sentence in sentences)
            if not complete or not allowed(job):
                continue
            if job.get("source_document_id"):
                store.get(job["source_document_id"])
        except Exception as exc:
            record_failure(job, exc, folder)
            video_store.save(job)
            continue
        for item in job.get("nodes") or []:
            if item.get("status") in {"running", "failed"}:
                item.update(status="pending", error=None)
        job.update(status="queued", error=None, error_code=None, error_kind=None,
                   automatic_resumes=int(job.get("automatic_resumes") or 0) + 1,
                   progress={"stage": "服务重启后恢复，等待继续", "done": 0, "total": 1})
        append_event(video_store, job, "stage_changed",
                     message="服务重启后自动恢复：复用已完成的配音与渲染分段")
        video_store.save(job)
        schedule(run_job(video_store, job, app.state.media_store))
