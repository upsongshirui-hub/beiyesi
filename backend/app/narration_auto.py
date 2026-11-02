"""正文变更后的自动重做：账本与教师偏好（T5.4）。

决策依据：
- §2.7 D1：正文改动后**自动重新生成讲稿与配音**（已确认）。
- §2.8 E3：**自动重做，只告警不封顶**（已确认）。不封顶意味着费用只能事后发现，
  因此必须有**事后可见的账本**——这是可见性，不是限制。

⚠️ 「一键关闭自动重做」在文档 §2.7 中被明确标注为**我的建议、用户未确认**。
本模块按任务表实现该开关，但**默认开启**（即已确认的自动重做行为）；它是一次性的
偏好设置，不是用量闸门，也不会限制任何人。
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from .auth import require_roles

router = APIRouter(tags=["智慧讲解"])

LEDGER_FILE = "narration_auto_redo.json"
PREFS_FILE = "narration_prefs.json"
MAX_EVENTS = 500


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _write_json(path: Path, data: Any) -> None:
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for attempt in range(6):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(.02 * 2 ** attempt)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Ledger:
    """自动重做账本：只追加，按 owner/tenant 隔离读取。"""

    def __init__(self, storage_dir: str | Path, *, repository=None):
        self.path = Path(storage_dir) / LEDGER_FILE
        self.repository = repository

    def read(self) -> list[dict[str, Any]]:
        if self.repository:
            return self.repository.read_events(limit=MAX_EVENTS)
        data = _read_json(self.path, [])
        return data if isinstance(data, list) else []

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        if self.repository:
            return self.repository.append_event(event)
        events = [*self.read(), event][-MAX_EVENTS:]
        _write_json(self.path, events)
        return event


class Prefs:
    """教师偏好。默认 auto_redo = True，即已确认的自动重做行为。"""

    def __init__(self, storage_dir: str | Path, *, repository=None):
        self.path = Path(storage_dir) / PREFS_FILE
        self.repository = repository

    def read(self, actor: Any) -> dict[str, Any]:
        if self.repository:
            return self.repository.read_preferences(actor)
        data = _read_json(self.path, {})
        entry = (data.get(actor.id) if isinstance(data, dict) else None) or {}
        return {"auto_redo": entry.get("auto_redo", True) is not False,
                "updated_at": entry.get("updated_at")}

    def write(self, actor: Any, auto_redo: bool) -> dict[str, Any]:
        if self.repository:
            return self.repository.write_preferences(actor, auto_redo)
        data = _read_json(self.path, {})
        if not isinstance(data, dict):
            data = {}
        data[actor.id] = {"auto_redo": bool(auto_redo), "updated_at": _now()}
        _write_json(self.path, data)
        return {"auto_redo": bool(auto_redo), "updated_at": data[actor.id]["updated_at"]}


class PrefsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto_redo: bool


def _storage_dir(request: Request) -> Path:
    from .narration import _store
    return _store(request).storage_dir


def preferences_for(request: Request) -> Prefs:
    return Prefs(_storage_dir(request), repository=getattr(request.app.state, 'narration_auto_repository', None))


def ledger_for(request: Request) -> Ledger:
    return Ledger(_storage_dir(request), repository=getattr(request.app.state, 'narration_auto_repository', None))


def _summarise(events: list[dict[str, Any]]) -> dict[str, Any]:
    month = f"{datetime.now(timezone.utc).year:04d}-{datetime.now(timezone.utc).month:02d}"
    this_month = [event for event in events if str(event.get("at", "")).startswith(month)]
    return {"month": month, "events": len(this_month),
            "sections": sum(len(event.get("section_block_ids") or []) for event in this_month),
            "scheduled": sum(len(event.get("scheduled_jobs") or []) for event in this_month)}


@router.get("/narration-auto-redo")
def read_auto_redo(request: Request, days: int = 30, actor=Depends(require_roles("teacher"))):
    """自动重做账本（T5.4）：**可见性，不是限制**。

    阈值未配置（0）时不产生告警，但月度合计始终返回——E3 要求"事后可见"。
    """
    mine = [event for event in ledger_for(request).read()
            if event.get("owner_id") == actor.id and event.get("tenant_id") == actor.tenant_id]
    window = max(1, min(days, 365))
    cutoff = datetime.now(timezone.utc) - timedelta(days=window)
    recent = [event for event in mine
              if (parsed := _parse(event.get("at"))) is not None and parsed >= cutoff]
    month = _summarise(mine)
    threshold = int(getattr(request.app.state.settings, "narration_auto_redo_monthly_warning", 0) or 0)
    warning = None
    if threshold and month["events"] > threshold:
        warning = {"threshold": threshold, "count": month["events"],
                   "message": f"本月已自动重做 {month['events']} 次讲解，超过提醒阈值 {threshold} 次。只提醒，不限制。"}
    return {"events": sorted(recent, key=lambda event: event.get("at", ""), reverse=True),
            "days": window, "this_month": month, "warning": warning,
            "auto_redo": preferences_for(request).read(actor)["auto_redo"]}


@router.get("/narration-preferences")
def read_preferences(request: Request, actor=Depends(require_roles("teacher"))):
    return preferences_for(request).read(actor)


@router.put("/narration-preferences")
def write_preferences(body: PrefsRequest, request: Request, actor=Depends(require_roles("teacher"))):
    """一键开关自动重做。

    ⚠️ 文档 §2.7 把这一条记为**我的建议、用户未确认**；默认仍是开启的自动重做。
    """
    if getattr(request.app.state, 'narration_auto_repository', None):
        from .document_repository import release_document_auth_read
        release_document_auth_read(request)
    return preferences_for(request).write(actor, body.auto_redo)
