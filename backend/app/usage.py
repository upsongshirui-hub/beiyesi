"""模型用量统计与阈值告警（T8.1）。

口径（2026-10-08 确认，§2.10 G3）：**只统计、只告警，不阻断任何人的使用**。
阈值未配置（0）时不产生告警。

数据来源是持久化的任务文件（`job_*.json`），而不是进程内的 `_jobs` 字典——
用量报表必须跨越重启仍然准确。
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request

from .auth import require_roles
from .pricing import cost_summary, price_table
from .qmd import _settings_store

router = APIRouter(tags=["用量"])

# 供应商把 usage 原样回传：OpenAI Responses 用 input_tokens/output_tokens，
# Chat Completions 兼容接口多用 prompt_tokens/completion_tokens。
_INPUT_KEYS = ("input_tokens", "prompt_tokens")
_OUTPUT_KEYS = ("output_tokens", "completion_tokens")


def _count(record: dict[str, Any], keys: tuple[str, ...]) -> int:
    for key in keys:
        value = record.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return 0


def _cached_tokens(record: dict[str, Any]) -> int:
    for key in ("input_tokens_details", "prompt_tokens_details"):
        details = record.get(key)
        if isinstance(details, dict):
            value = details.get("cached_tokens")
            if isinstance(value, int) and not isinstance(value, bool):
                return value
    return 0


def _usage_records(job: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for key in ("usage", "pipeline_usage", "resource_validation_usage"):
        value = job.get(key)
        if isinstance(value, list):
            records.extend(item for item in value if isinstance(item, dict))
    return records


def _total_tokens(record: dict[str, Any], input_tokens: int, output_tokens: int) -> int:
    """优先采用供应商回传的 total_tokens：有的兼容接口只给总数、不给输入输出拆分。"""
    recorded = record.get("total_tokens")
    if isinstance(recorded, int) and not isinstance(recorded, bool):
        return recorded
    return input_tokens + output_tokens


def _is_model_call(record: dict[str, Any]) -> bool:
    """检查点复用与本地保留不产生新调用，不计入调用次数。"""
    if record.get("reused_checkpoint") or record.get("local_preservation"):
        return False
    tokens = (_count(record, _INPUT_KEYS) + _count(record, _OUTPUT_KEYS)
              + _count(record, ("total_tokens",)))
    return tokens > 0


def _day_of(job: dict[str, Any]) -> str:
    stamp = str(job.get("completed_at") or job.get("created_at") or "")
    return stamp[:10] if len(stamp) >= 10 else ""


def _blank() -> dict[str, int]:
    return {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "total_tokens": 0}


def _add(bucket: dict[str, int], record: dict[str, Any]) -> None:
    # 复用检查点与本地保留既不是新调用，也不该把它们可能携带的历史 token 再算一次
    # （那会重复计费）。口径与 tools/audit_qmd_acceptance.py 一致。
    if not _is_model_call(record):
        return
    bucket["calls"] += 1
    input_tokens = _count(record, _INPUT_KEYS)
    output_tokens = _count(record, _OUTPUT_KEYS)
    bucket["input_tokens"] += input_tokens
    bucket["output_tokens"] += output_tokens
    bucket["cached_tokens"] += _cached_tokens(record)
    bucket["total_tokens"] += _total_tokens(record, input_tokens, output_tokens)


def job_usage_summary(job: dict[str, Any], settings: Any) -> dict[str, Any]:
    """单个任务到当前为止的实时用量与费用（T4.3）。

    与 `/usage/summary` 共用同一套归一化与计费口径（见 pricing.py），
    因此生成过程中看到的数字与事后报表一致。
    """
    totals = _blank()
    for record in _usage_records(job):
        _add(totals, record)
    totals["cost"] = cost_summary(totals["input_tokens"], totals["output_tokens"],
                                  price_table(settings))
    return totals


@router.get("/usage/summary")
def usage_summary(request: Request, days: int = 30,
                  actor=Depends(require_roles("teacher", "admin"))):
    """按日 / 按操作汇总模型用量。教师看自己的，管理员看本租户全部。"""
    store = _settings_store(request)
    settings = request.app.state.settings
    window = max(1, min(int(days), 365))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=window)).strftime("%Y-%m-%d")
    is_admin = getattr(actor, "role", None) == "admin"

    totals = _blank()
    by_day: dict[str, dict[str, int]] = defaultdict(_blank)
    by_operation: dict[str, dict[str, int]] = defaultdict(_blank)
    counted_jobs = 0

    for path in sorted(store.storage_dir.glob("job_*.json")):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            continue
        if not isinstance(job, dict) or job.get("tenant_id") != actor.tenant_id:
            continue
        if not is_admin and job.get("owner_id") != actor.id:
            continue
        day = _day_of(job)
        if not day or day < cutoff:
            continue
        records = _usage_records(job)
        if not records:
            continue
        counted_jobs += 1
        operation = str(job.get("operation") or "unknown")
        for record in records:
            _add(totals, record)
            _add(by_day[day], record)
            _add(by_operation[operation], record)

    limit = int(getattr(settings, "usage_daily_token_warning", 0) or 0)
    warning = None
    if limit > 0 and by_day:
        day, worst = max(by_day.items(), key=lambda item: item[1]["total_tokens"])
        if worst["total_tokens"] >= limit:
            warning = {
                "daily_token_warning": limit,
                "day": day,
                "total_tokens": worst["total_tokens"],
                "message": ("%s 当日模型用量 %s tokens，已达到告警阈值 %s tokens。"
                            "本平台只告警、不限制用量。" % (day, format(worst["total_tokens"], ","),
                                                          format(limit, ","))),
            }

    return {
        "window_days": window,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "tenant" if is_admin else "self",
        "jobs_counted": counted_jobs,
        "totals": totals,
        "by_day": [{"day": day, **bucket} for day, bucket in sorted(by_day.items(), reverse=True)],
        "by_operation": [{"operation": name, **bucket}
                         for name, bucket in sorted(by_operation.items(),
                                                    key=lambda item: item[1]["total_tokens"], reverse=True)],
        "limit": {"daily_token_warning": limit, "configured": limit > 0, "enforced": False},
        "warning": warning,
    }
