"""独立渲染服务：把 Playwright + ffmpeg 从平台进程里拆出去。

平台只负责提交任务、查询状态、取消；渲染服务可以单独部署/扩容/崩溃隔离。

启动（在 backend 目录）：
    ..\\.venv\\Scripts\\uvicorn app.render_service:app --host 127.0.0.1 --port 8010
平台侧配置环境变量后自动改用本服务：
    JINKE_RENDER_SERVICE_URL=http://127.0.0.1:8010
未配置时平台仍走原来的 MCP 本机渲染路径（行为不变）。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from .teaching_video_render import (RenderCancelled, RenderOptions, VERSION,
                                    capability_detail, render)

app = FastAPI(title="贝叶斯渲染服务", version=VERSION)
_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()
MAX_TIMEOUT = 3 * 3600


class RenderRequest(BaseModel):
    manifest_path: str = Field(min_length=1)
    timeout_seconds: int = Field(default=900, ge=30, le=MAX_TIMEOUT)
    options: dict[str, Any] = Field(default_factory=dict)


def _public(job: dict[str, Any]) -> dict[str, Any]:
    return {key: job.get(key) for key in ("job_id", "status", "created_at", "started_at",
                                          "finished_at", "progress", "result", "error",
                                          "error_code", "manifest_path", "renderer")}


def _progress_of(manifest_path: str) -> dict[str, Any] | None:
    path = Path(manifest_path).parent / "render-progress.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _runner(job: dict[str, Any], options: RenderOptions) -> None:
    manifest_path = Path(job["manifest_path"])
    cancel_flag = manifest_path.parent / "render-cancel.flag"
    try:
        with _LOCK:
            job.update(status="running", started_at=time.time())
        result = render(manifest_path, options)
        with _LOCK:
            job.update(status="succeeded", result=result, finished_at=time.time())
    except RenderCancelled as exc:
        with _LOCK:
            job.update(status="cancelled", error=str(exc), error_code="RENDER_CANCELLED",
                       finished_at=time.time())
    except Exception as exc:  # noqa: BLE001 - 服务边界必须回结构化错误
        with _LOCK:
            job.update(status="failed", error=str(exc)[:600], error_code="RENDER_FAILED",
                       finished_at=time.time())
    finally:
        try:
            cancel_flag.unlink()
        except OSError:
            pass


@app.get("/healthz")
def healthz() -> dict[str, Any]:
    detail = capability_detail()
    with _LOCK:
        active = sum(1 for job in _JOBS.values() if job.get("status") in {"queued", "running"})
        total = len(_JOBS)
    return {"ok": True, "renderer": VERSION, "ready": detail["ready"],
            "dependencies": detail, "active": active, "jobs": total,
            "service": "jinke-render-service"}


@app.post("/render", status_code=202)
def submit(body: RenderRequest) -> dict[str, Any]:
    manifest_path = Path(body.manifest_path).expanduser()
    if not manifest_path.is_file():
        raise HTTPException(status_code=422, detail="manifest 不存在")
    options = RenderOptions(**{key: value for key, value in body.options.items()
                               if key in RenderOptions.__dataclass_fields__})
    job_id = "rnd_" + uuid.uuid4().hex[:16]
    job: dict[str, Any] = {"job_id": job_id, "status": "queued", "created_at": time.time(),
                           "started_at": None, "finished_at": None, "result": None,
                           "error": None, "error_code": None, "renderer": VERSION,
                           "manifest_path": str(manifest_path.resolve()),
                           "timeout_seconds": body.timeout_seconds}
    with _LOCK:
        _JOBS[job_id] = job
    threading.Thread(target=_runner, args=(job, options), daemon=True, name=f"render-{job_id}").start()
    return _public(job)


@app.get("/render/{job_id}")
def status(job_id: str) -> dict[str, Any]:
    with _LOCK:
        job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="渲染任务不存在")
    view = _public(job)
    progress = _progress_of(job["manifest_path"])
    if progress:
        view["progress"] = progress
    if job.get("status") == "running" and job.get("timeout_seconds"):
        if time.time() - (job.get("started_at") or job["created_at"]) > job["timeout_seconds"]:
            try:
                (Path(job["manifest_path"]).parent / "render-cancel.flag").write_text("timeout", encoding="utf-8")
            except OSError:
                pass
            view["timeout"] = True
    return view


@app.post("/render/{job_id}/cancel")
def cancel(job_id: str) -> dict[str, Any]:
    with _LOCK:
        job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="渲染任务不存在")
    if job.get("status") in {"succeeded", "failed", "cancelled"}:
        return _public(job)
    try:
        (Path(job["manifest_path"]).parent / "render-cancel.flag").write_text("cancelled", encoding="utf-8")
    except OSError:
        pass
    with _LOCK:
        job["cancel_requested"] = True
    return _public(job)
