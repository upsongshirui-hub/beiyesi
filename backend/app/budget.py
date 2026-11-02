"""Single-web-process admission limits, backed by existing persistent jobs.

These count accepted jobs/attempts, not money or supplier requests. Worker-mode
Word/video snapshots are freshly read from the authoritative database queue.
No process lock is held while awaiting a supplier or executing a long job.
"""
from __future__ import annotations

from datetime import datetime, timezone
from contextlib import contextmanager
from threading import RLock
import os
from typing import Any
from uuid import uuid4

from .core import AppError
from .qmd import job_is_active

_submission_lock = RLock()


@contextmanager
def paid_submission(request):
    """Serialize check + persist; callers must never await inside this scope."""
    with _submission_lock:
        yield


def record_paid_attempt(job):
    """Retries on the same video keep earlier attempts without a new ledger."""
    attempts = job.setdefault('paid_submissions', [])
    if not attempts and job.get('created_at'):
        attempts.append(job['created_at'])
    stamp = datetime.now(timezone.utc).isoformat()
    # A freshly built job's created_at is its first admission.
    if len(attempts) != 1 or attempts[0] != job.get('created_at') or job.get('retry_count'):
        attempts.append(stamp)
    return job


def _all_jobs(request):
    state = request.app.state
    # These stores normally initialize at startup. A video store is lazy, so
    # initialize it here to count persisted videos after a web process restart.
    if getattr(state.settings, 'qmd_storage_dir', None):
        from .teaching_video import jobs
        from .document_repository import narration_store_for
        jobs(request)
        narration_store_for(request.app)
    groups = [getattr(getattr(state, 'qmd_store', None), '_jobs', {}),
              getattr(getattr(state, 'word_authoring_store', None), 'jobs', {}),
              getattr(getattr(state, 'teaching_video_jobs', None), 'items', {}),
              getattr(getattr(state, 'narration_store', None), '_jobs', {})]
    return [job for group in groups for job in list(group.values())]


@contextmanager
def paid_operation(request, actor, *, action, source_id=None):
    """Persist a synchronous supplier action in the existing narration jobs.

    Only admission is locked. Finalization runs even on cancellation; a process
    crash is marked failed by NarrationStore recovery, never auto-replayed.
    """
    from .document_repository import narration_store_for
    store = narration_store_for(request.app)
    with paid_submission(request):
        assert_paid_capacity(request, action=action)
        job = {'job_id': 'narjob_' + uuid4().hex[:16], 'kind': 'paid_action',
               'owner_id': actor.id, 'tenant_id': actor.tenant_id,
               'source_document_id': source_id, 'action': action,
               'status': 'running', 'created_at': datetime.now(timezone.utc).isoformat()}
        store.put_job(job)
    try:
        yield job
    except BaseException:
        job['status'] = 'failed'
        raise
    else:
        job['status'] = 'succeeded'
    finally:
        store.put_job(job)


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.getenv(name, str(default)) or default))
    except (TypeError, ValueError):
        return default


def concurrency_limit() -> int:
    return _int_env("PAID_CONCURRENCY_LIMIT", 8)


def daily_job_limit() -> int:
    return _int_env("PAID_DAILY_JOB_LIMIT", 200)


def _created_today(job: dict[str, Any], *, now: datetime) -> bool:
    stamp = job.get("created_at")
    if not stamp:
        return False
    try:
        created = datetime.fromisoformat(str(stamp))
    except ValueError:
        return False
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return created.date() == now.date()


def assert_paid_capacity(request, *, action: str = "生成") -> dict[str, int]:
    """在创建新的付费任务前调用；超限时抛 429 并给出可读原因与下一步。

    返回当前用量，便于调用方写进日志/响应（不含任何凭据）。
    """
    settings = request.app.state.settings
    tenant_id = getattr(request.app.state, "tenant_id", None) or settings.tenant_id
    now = datetime.now(timezone.utc)
    jobs = [job for job in _all_jobs(request) if job.get('tenant_id') == tenant_id]
    active = sum(1 for job in jobs if (job_is_active(job, now=now) if
        str(job.get('job_id', '')).startswith('job_') else job.get('status') in {'queued', 'running', 'retrying'}))
    today = sum(sum(_created_today({'created_at': stamp}, now=now)
                    for stamp in job['paid_submissions']) if job.get('paid_submissions')
                else _created_today(job, now=now) for job in jobs)

    limit = concurrency_limit()
    if limit and active >= limit:
        raise AppError(
            429, "PAID_CONCURRENCY_EXCEEDED",
            f"当前同时进行的{action}任务已达上限（{active}/{limit}）。请等待已有任务结束，或先停止不需要的任务。",
            {"active": active, "limit": limit},
        )
    daily = daily_job_limit()
    if daily and today >= daily:
        raise AppError(
            429, "PAID_DAILY_LIMIT_EXCEEDED",
            f"今天的{action}任务已达到日额度上限（{today}/{daily}）。如确需继续，请管理员调整 PAID_DAILY_JOB_LIMIT。",
            {"today": today, "limit": daily},
        )
    return {"active": active, "today": today, "concurrency_limit": limit, "daily_limit": daily}
