# -*- coding: utf-8 -*-
"""教师改动 diff：记录"老师把模型的哪一处改成了什么"（学习闭环的数据入口）。

只记录**字段级差异摘要**，不存教材全文、不存学生信息；用于回答：
"模型哪里常被改？改成什么？" → 反哺技能与提示词。
"""
from __future__ import annotations

import json
from typing import Any

MAX_SNIPPET = 120


def _short(value: Any) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    return text[:MAX_SNIPPET]


def resource_diff(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any]:
    """资源级差异：改了哪些字段、增删了哪些键、模板/类型是否变化。"""
    before = before or {}
    changed = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        changed.append({"field": key, "before": _short(old), "after": _short(new)})
    return {
        "changed_fields": [row["field"] for row in changed],
        "changes": changed[:12],
        "added_fields": sorted(set(after) - set(before)),
        "removed_fields": sorted(set(before) - set(after)),
        "template_changed": before.get("template_id") != after.get("template_id"),
        "type_changed": before.get("type") != after.get("type"),
        "changed_count": len(changed),
    }
