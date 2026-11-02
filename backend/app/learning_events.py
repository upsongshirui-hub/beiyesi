# -*- coding: utf-8 -*-
"""学习事件：每次生成结束写一行 JSONL，供后续技能迭代与体检统计使用（不存教材全文/学生信息）。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def events_path(storage_dir: Path) -> Path:
    directory = storage_dir / "_learning"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "events.jsonl"


ALLOWED_KEYS = {
    "kind", "job_id", "operation", "status", "error_code", "stage", "pipeline_version",
    "revision_id", "resumable", "created_at", "completed_at", "source_document_id",
    "resource_id", "changed_fields", "changes", "added_fields", "removed_fields",
    "template_changed", "type_changed", "changed_count", "preset_id", "owner_id",
    "score", "grade", "passed", "tenant_id", "case_ids", "case_count", "reason",
}


def record_event(storage_dir: Path, event: dict[str, Any]) -> None:
    """追加一条学习事件；只保留白名单字段（不写教材全文/学生信息），失败不影响主流程。"""
    try:
        safe = {key: value for key, value in event.items() if key in ALLOWED_KEYS}
        row = {"recorded_at": _now(), **safe}
        with events_path(storage_dir).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        return


def record_job_terminal(storage_dir: Path, job: dict[str, Any]) -> None:
    """任务进入终态时记录：状态/错误码/阶段/耗时（分钟）/是否来自续跑。"""
    status = job.get("status")
    if status not in TERMINAL:
        return
    record_event(storage_dir, {
        "kind": "job_terminal", "job_id": job.get("job_id"),
        "operation": job.get("operation"), "status": status,
        "owner_id": job.get("owner_id"), "tenant_id": job.get("tenant_id"),
        "error_code": job.get("error_code"), "stage": job.get("stage"),
        "pipeline_version": job.get("pipeline_version"),
        "revision_id": job.get("input_revision_id"),
        "resumable": job.get("resumable"),
        "created_at": job.get("created_at"), "completed_at": job.get("completed_at"),
    })
