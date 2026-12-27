"""Student & teacher-preview API for the built-in Jupyter Notebook experiment workbench."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .core import AppError, begin_idempotency, finish_idempotency, get_db, require_roles
from .courses import authorized_course
from .experiment_catalog import compute_experiment_metrics, resolve_experiment_spec
from .models import ExperimentNotebookState, ExperimentSubmission, TenantMember, utcnow
from .word_course_access import _teacher_release


router = APIRouter(tags=["实验台"])

MAX_CELLS = 40
MAX_CELL_SOURCE = 24000
MAX_CELL_OUTPUT = 16000


class CellPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=80)
    cell_type: str = Field(pattern="^(code|markdown)$")
    title: str = Field(default="", max_length=160)
    source: str = Field(default="", max_length=MAX_CELL_SOURCE)
    required: bool = False
    execution_count: int = Field(default=0, ge=0, le=99999)
    status: str = Field(default="idle", pattern="^(idle|ok|error)$")
    stdout: str = Field(default="", max_length=MAX_CELL_OUTPUT)
    stderr: str = Field(default="", max_length=MAX_CELL_OUTPUT)
    plots_count: int = Field(default=0, ge=0, le=20)
    table_preview: str = Field(default="", max_length=12000)


class CheckpointPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=80)
    passed: bool = False
    detail: str = Field(default="", max_length=300)


class ProgressRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=1, max_length=160)
    scene: str = Field(min_length=1, max_length=180)
    version: str = Field(min_length=1, max_length=160)
    action: str = Field(default="save", pattern="^(open|run|save|reset)$")
    cells: list[CellPayload] = Field(default_factory=list, max_length=MAX_CELLS)
    checkpoint_results: list[CheckpointPayload] = Field(default_factory=list, max_length=20)
    run_delta: StrictInt = Field(default=0, ge=0, le=50)
    success_delta: StrictInt = Field(default=0, ge=0, le=50)
    error_delta: StrictInt = Field(default=0, ge=0, le=50)
    student_note: str = Field(default="", max_length=2000)


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=1, max_length=160)
    scene: str = Field(min_length=1, max_length=180)
    version: str = Field(min_length=1, max_length=160)
    cells: list[CellPayload] = Field(min_length=1, max_length=MAX_CELLS)
    checkpoint_results: list[CheckpointPayload] = Field(default_factory=list, max_length=20)
    run_delta: StrictInt = Field(default=0, ge=0, le=50)
    success_delta: StrictInt = Field(default=0, ge=0, le=50)
    error_delta: StrictInt = Field(default=0, ge=0, le=50)
    student_note: str = Field(default="", max_length=2000)
    client_event_id: str = Field(min_length=8, max_length=128)


def _sanitize_cells(spec: dict[str, Any], raw_cells: list[CellPayload]) -> list[dict[str, Any]]:
    required_ids = {c["id"] for c in spec.get("cells", []) if c.get("required")}
    if not raw_cells:
        return [
            {
                "id": c["id"], "cell_type": c["cell_type"], "title": c.get("title", ""),
                "source": c["source"], "required": bool(c.get("required")),
                "execution_count": 0, "status": "idle", "stdout": "", "stderr": "",
                "plots_count": 0, "table_preview": "",
            }
            for c in spec.get("cells", [])
        ]
    seen: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for item in raw_cells[:MAX_CELLS]:
        cid = item.id
        if cid in seen:
            continue
        seen.add(cid)
        cleaned.append({
            "id": cid,
            "cell_type": item.cell_type,
            "title": item.title[:160],
            "source": item.source[:MAX_CELL_SOURCE],
            "required": cid in required_ids,
            "execution_count": int(item.execution_count),
            "status": item.status,
            "stdout": item.stdout[:MAX_CELL_OUTPUT],
            "stderr": item.stderr[:MAX_CELL_OUTPUT],
            "plots_count": int(item.plots_count),
            "table_preview": item.table_preview[:12000],
        })
    return cleaned


def _state_summary(record: ExperimentNotebookState | None, spec: dict[str, Any]) -> dict[str, Any]:
    if record is None:
        return {
            "status": "not_started",
            "progress_percent": 0,
            "completed_cells": 0,
            "required_cells": sum(1 for c in spec["cells"] if c.get("cell_type") == "code" and c.get("required")),
            "run_count": 0,
            "success_run_count": 0,
            "error_run_count": 0,
            "passed_checkpoints": 0,
            "total_checkpoints": len(spec.get("checkpoints") or []),
            "checkpoint_results": [
                {"id": cp["id"], "label": cp["label"], "hint": cp["hint"], "passed": False, "detail": "待运行校验"}
                for cp in spec.get("checkpoints") or []
            ],
            "quality_score": None,
            "quality_tier": "not_started",
            "student_note": "",
            "submission_count": 0,
            "started_at": "",
            "last_run_at": "",
            "submitted_at": "",
        }
    return {
        "status": record.status,
        "progress_percent": record.progress_percent,
        "completed_cells": record.completed_cells,
        "required_cells": record.required_cells,
        "run_count": record.run_count,
        "success_run_count": record.success_run_count,
        "error_run_count": record.error_run_count,
        "passed_checkpoints": record.passed_checkpoints,
        "total_checkpoints": record.total_checkpoints,
        "checkpoint_results": list(record.checkpoint_results_json or []),
        "quality_score": record.quality_score,
        "quality_tier": record.quality_tier,
        "student_note": record.student_note or "",
        "submission_count": record.submission_count,
        "started_at": record.started_at.isoformat() if record.started_at else "",
        "last_run_at": record.last_run_at.isoformat() if record.last_run_at else "",
        "submitted_at": record.submitted_at.isoformat() if record.submitted_at else "",
    }


def _spec_for_course(course) -> dict[str, Any]:
    meta = course.lesson_json.get("course") or {}
    sections = course.lesson_json.get("sections") or []
    section_titles = [str(s.get("title") or "") for s in sections if isinstance(s, dict)]
    return resolve_experiment_spec(
        course_title=str(meta.get("title") or ""),
        subject=str(meta.get("subject") or ""),
        section_titles=section_titles,
    )


@router.get("/experiments/workspace")
def experiment_workspace(
    course_id: str | None = None,
    scene: str = "",
    version: str | None = None,
    chapter_no: int | None = None,
    db=Depends(get_db),
    actor=Depends(require_roles("student", "teacher")),
):
    """Load the Jupyter Notebook workspace for an authorized student or teacher preview."""
    if actor.role == "teacher":
        if course_id:
            if scene and scene != "teacher-preview":
                raise AppError(403, "TEACHER_PREVIEW_ONLY", "教师演示仅支持预览场景。")
            if not version:
                raise AppError(422, "VERSION_REQUIRED", "请提供课程版本号。")
            course = _teacher_release(db, actor, course_id, version)
            spec = _spec_for_course(course)
            course_meta = course.lesson_json.get("course") or {}
            return {
                "mode": "teacher-preview",
                "can_submit": False,
                "course": {
                    "id": course.course_id,
                    "title": str(course_meta.get("title") or ""),
                    "subject": str(course_meta.get("subject") or ""),
                    "version": course.version,
                    "scene": "teacher-preview",
                },
                "experiment": spec,
                "cells": _sanitize_cells(spec, []),
                "state": _state_summary(None, spec),
                "pyodide_base_url": "/portal-assets/vendor/pyodide/v0.27.7/full/",
                "font_url": "/portal-assets/fonts/JinkeCJK-Regular.otf",
            }
        # Teacher draft preview (before publication) using chapter_no or generic template
        spec = resolve_experiment_spec(chapter_no=chapter_no)
        return {
            "mode": "teacher-preview",
            "can_submit": False,
            "course": {
                "id": "",
                "title": spec["title"],
                "subject": "经济数据挖掘与分析",
                "version": "draft-preview",
                "scene": "teacher-preview",
            },
            "experiment": spec,
            "cells": _sanitize_cells(spec, []),
            "state": _state_summary(None, spec),
            "pyodide_base_url": "/portal-assets/vendor/pyodide/v0.27.7/full/",
            "font_url": "/portal-assets/fonts/JinkeCJK-Regular.otf",
        }

    # Student path: strictly authorize course, scene and version
    if not course_id or not scene or scene == "teacher-preview":
        raise AppError(404, "COURSE_UNAVAILABLE", "课件未发布、已撤回或不属于当前班级。")
    course = authorized_course(db, actor, course_id, scene, version)
    spec = _spec_for_course(course)
    record = db.scalar(select(ExperimentNotebookState).where(
        ExperimentNotebookState.tenant_id == actor.tenant_id,
        ExperimentNotebookState.member_id == actor.id,
        ExperimentNotebookState.course_id == course.course_id,
        ExperimentNotebookState.scene == scene,
        ExperimentNotebookState.version == course.version,
    ))
    saved_cells = list(record.cells_json or []) if record and record.cells_json else _sanitize_cells(spec, [])
    course_meta = course.lesson_json.get("course") or {}
    return {
        "mode": "student",
        "can_submit": True,
        "course": {
            "id": course.course_id,
            "title": str(course_meta.get("title") or ""),
            "subject": str(course_meta.get("subject") or ""),
            "version": course.version,
            "scene": scene,
        },
        "experiment": spec,
        "cells": saved_cells,
        "state": _state_summary(record, spec),
        "pyodide_base_url": "/portal-assets/vendor/pyodide/v0.27.7/full/",
        "font_url": "/portal-assets/fonts/JinkeCJK-Regular.otf",
    }


@router.post("/experiments/progress")
def save_experiment_progress(
    body: ProgressRequest,
    db=Depends(get_db),
    actor=Depends(require_roles("student")),
):
    """Persist student notebook cells, run counts, checkpoints and server-computed quality."""
    if body.scene == "teacher-preview":
        raise AppError(404, "COURSE_UNAVAILABLE", "课件未发布、已撤回或不属于当前班级。")
    course = authorized_course(db, actor, body.course_id, body.scene, body.version)
    spec = _spec_for_course(course)
    now = utcnow()

    db.scalar(select(TenantMember).where(TenantMember.id == actor.id).with_for_update())
    record = db.scalar(select(ExperimentNotebookState).where(
        ExperimentNotebookState.tenant_id == actor.tenant_id,
        ExperimentNotebookState.member_id == actor.id,
        ExperimentNotebookState.course_id == course.course_id,
        ExperimentNotebookState.scene == body.scene,
        ExperimentNotebookState.version == course.version,
    ))
    if record is None:
        record = ExperimentNotebookState(
            tenant_id=actor.tenant_id,
            member_id=actor.id,
            course_id=course.course_id,
            scene=body.scene,
            version=course.version,
            experiment_id=spec["experiment_id"],
            chapter_no=int(spec.get("chapter_no") or 0),
            status="started",
            cells_json=_sanitize_cells(spec, body.cells),
            checkpoint_results_json=[],
            started_at=now,
            updated_at=now,
        )
        db.add(record)
        db.flush()

    if body.action == "reset":
        cells = _sanitize_cells(spec, [])
        record.cells_json = cells
        record.checkpoint_results_json = [
            {"id": cp["id"], "label": cp["label"], "hint": cp["hint"], "passed": False, "detail": "已重置，待重新运行"}
            for cp in spec.get("checkpoints") or []
        ]
        if record.status != "submitted":
            record.status = "started"
            record.progress_percent = 0
            record.completed_cells = 0
            record.passed_checkpoints = 0
            record.quality_score = None
            record.quality_tier = "not_started"
        record.updated_at = now
        db.commit()
        return {"state": _state_summary(record, spec), "cells": cells}

    cells = _sanitize_cells(spec, body.cells) if body.cells else list(record.cells_json or _sanitize_cells(spec, []))
    record.cells_json = cells
    record.run_count = int(record.run_count or 0) + int(body.run_delta)
    record.success_run_count = int(record.success_run_count or 0) + int(body.success_delta)
    record.error_run_count = int(record.error_run_count or 0) + int(body.error_delta)
    if body.run_delta > 0 or body.action == "run":
        record.last_run_at = now
    if body.student_note or body.action == "save":
        record.student_note = body.student_note[:2000]

    next_status = record.status
    if next_status != "submitted":
        if record.run_count > 0 or any(c.get("execution_count", 0) > 0 for c in cells):
            next_status = "in_progress"
        else:
            next_status = "started"

    raw_cps = [cp.model_dump() for cp in body.checkpoint_results] if body.checkpoint_results else list(record.checkpoint_results_json or [])
    metrics = compute_experiment_metrics(
        spec,
        cells,
        raw_cps,
        run_count=record.run_count,
        success_run_count=record.success_run_count,
        status=next_status,
    )
    record.status = next_status
    record.progress_percent = metrics["progress_percent"]
    record.completed_cells = metrics["completed_cells"]
    record.required_cells = metrics["required_cells"]
    record.checkpoint_results_json = metrics["checkpoint_results"]
    record.passed_checkpoints = metrics["passed_checkpoints"]
    record.total_checkpoints = metrics["total_checkpoints"]
    record.quality_score = metrics["quality_score"]
    record.quality_tier = metrics["quality_tier"]
    record.updated_at = now
    db.commit()
    return {"state": _state_summary(record, spec)}


@router.post("/experiments/submit")
def submit_experiment(
    body: SubmitRequest,
    request: Request,
    db=Depends(get_db),
    actor=Depends(require_roles("student")),
):
    """Create an immutable experiment submission snapshot and sync quality to analytics."""
    if body.scene == "teacher-preview":
        raise AppError(404, "COURSE_UNAVAILABLE", "课件未发布、已撤回或不属于当前班级。")
    course = authorized_course(db, actor, body.course_id, body.scene, body.version)
    spec = _spec_for_course(course)
    payload = {
        "course_id": body.course_id,
        "scene": body.scene,
        "version": body.version,
        "client_event_id": body.client_event_id,
    }
    scope = (
        ExperimentSubmission.tenant_id == actor.tenant_id,
        ExperimentSubmission.member_id == actor.id,
        ExperimentSubmission.course_id == course.course_id,
        ExperimentSubmission.scene == body.scene,
        ExperimentSubmission.version == course.version,
    )
    for _ in range(3):
        previous = begin_idempotency(db, request, actor, payload)
        if previous is not None:
            return previous
        try:
            existing = db.scalar(select(ExperimentSubmission).where(
                *scope, ExperimentSubmission.client_event_id == body.client_event_id,
            ))
            if existing is not None:
                state_rec = db.scalar(select(ExperimentNotebookState).where(
                    ExperimentNotebookState.tenant_id == actor.tenant_id,
                    ExperimentNotebookState.member_id == actor.id,
                    ExperimentNotebookState.course_id == course.course_id,
                    ExperimentNotebookState.scene == body.scene,
                    ExperimentNotebookState.version == course.version,
                ))
                result = {
                    "submission_id": existing.id,
                    "submission_no": existing.submission_no,
                    "submitted_at": existing.created_at.isoformat(),
                    "quality_score": existing.quality_score,
                    "quality_tier": existing.quality_tier,
                    "progress_percent": existing.progress_percent,
                    "state": _state_summary(state_rec, spec),
                }
                finish_idempotency(db, request, actor, payload, result)
                db.commit()
                return result

            now = utcnow()
            db.scalar(select(TenantMember).where(TenantMember.id == actor.id).with_for_update())
            record = db.scalar(select(ExperimentNotebookState).where(
                ExperimentNotebookState.tenant_id == actor.tenant_id,
                ExperimentNotebookState.member_id == actor.id,
                ExperimentNotebookState.course_id == course.course_id,
                ExperimentNotebookState.scene == body.scene,
                ExperimentNotebookState.version == course.version,
            ))
            cells = _sanitize_cells(spec, body.cells)
            prev_runs = int(record.run_count or 0) if record else 0
            prev_ok = int(record.success_run_count or 0) if record else 0
            prev_err = int(record.error_run_count or 0) if record else 0
            inferred_runs = sum(int(c.get("execution_count") or 0) for c in cells if c.get("cell_type") == "code")
            inferred_ok = sum(1 for c in cells if c.get("cell_type") == "code" and c.get("status") == "ok" and int(c.get("execution_count") or 0) > 0)
            total_runs = max(prev_runs + int(body.run_delta), inferred_runs)
            total_ok = max(prev_ok + int(body.success_delta), inferred_ok)
            total_err = prev_err + int(body.error_delta)

            metrics = compute_experiment_metrics(
                spec,
                cells,
                [cp.model_dump() for cp in body.checkpoint_results],
                run_count=total_runs,
                success_run_count=total_ok,
                status="submitted",
            )
            quality_score = int(metrics["quality_score"] if metrics["quality_score"] is not None else 0)
            quality_tier = metrics["quality_tier"] if metrics["quality_tier"] != "not_started" else "needs_work"

            latest_no = db.scalar(select(func.max(ExperimentSubmission.submission_no)).where(*scope)) or 0
            submission = ExperimentSubmission(
                tenant_id=actor.tenant_id,
                member_id=actor.id,
                course_id=course.course_id,
                scene=body.scene,
                version=course.version,
                experiment_id=spec["experiment_id"],
                chapter_no=int(spec.get("chapter_no") or 0),
                submission_no=latest_no + 1,
                cells_json=cells,
                checkpoint_results_json=metrics["checkpoint_results"],
                progress_percent=metrics["progress_percent"],
                passed_checkpoints=metrics["passed_checkpoints"],
                total_checkpoints=metrics["total_checkpoints"],
                quality_score=quality_score,
                quality_tier=quality_tier,
                run_count=total_runs,
                success_run_count=total_ok,
                student_note=body.student_note[:2000],
                client_event_id=body.client_event_id,
            )
            if record is None:
                record = ExperimentNotebookState(
                    tenant_id=actor.tenant_id,
                    member_id=actor.id,
                    course_id=course.course_id,
                    scene=body.scene,
                    version=course.version,
                    experiment_id=spec["experiment_id"],
                    chapter_no=int(spec.get("chapter_no") or 0),
                    started_at=now,
                )
                db.add(record)

            record.status = "submitted"
            record.cells_json = cells
            record.progress_percent = metrics["progress_percent"]
            record.completed_cells = metrics["completed_cells"]
            record.required_cells = metrics["required_cells"]
            record.run_count = total_runs
            record.success_run_count = total_ok
            record.error_run_count = total_err
            record.checkpoint_results_json = metrics["checkpoint_results"]
            record.passed_checkpoints = metrics["passed_checkpoints"]
            record.total_checkpoints = metrics["total_checkpoints"]
            record.quality_score = quality_score
            record.quality_tier = quality_tier
            record.student_note = body.student_note[:2000]
            record.last_run_at = now if total_runs > 0 else record.last_run_at
            record.submitted_at = now
            record.submission_count = latest_no + 1
            record.updated_at = now

            with db.begin_nested():
                db.add(submission)
                db.flush()

            result = {
                "submission_id": submission.id,
                "submission_no": submission.submission_no,
                "submitted_at": submission.created_at.isoformat(),
                "quality_score": quality_score,
                "quality_tier": quality_tier,
                "progress_percent": metrics["progress_percent"],
                "state": _state_summary(record, spec),
            }
            finish_idempotency(db, request, actor, payload, result)
            db.commit()
            return result
        except IntegrityError:
            db.rollback()
            continue
    raise AppError(409, "EXPERIMENT_BUSY", "实验正在提交，请稍后重试。")
