# -*- coding: utf-8 -*-
"""课件自动精修：平台自己把"能自动修的"修掉，不把核对工作推给教师。

原则（用户定调 2026-10-18）：**平台先自己做完课件**。教师只在最后验收，不做逐条核对。
因此这里只做**确定性、可解释、无副作用**的修复：
* 空标题 → 用设计蓝图里的标题补齐；
* 标题/描述里的 Markdown 残留（#、**、`）清理掉；
* 同一章重名标题加序号，避免学生页面出现两个"本节目录"；
* 空白、连续空格归一。

不做：改内容、加/删资源（那是模型的事）、伪造证据。
"""
from __future__ import annotations

import re
from typing import Any

_MARKDOWN = re.compile(r"(\*\*|__|`{1,3}|^#{1,6}\s+)", re.M)
_SPACES = re.compile(r"[ \t\u3000]{2,}")
TEXT_FIELDS = ("title", "description", "instructions", "instruction", "summary", "feedback")


def clean_text(value: str) -> str:
    text = _MARKDOWN.sub("", str(value))
    text = _SPACES.sub(" ", text)
    return text.strip()


def polish_resources(resources: list[dict[str, Any]],
                     blueprint_items: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """就地精修资源列表并返回修复报告（不抛错，保证生成不被精修阻断）。"""
    items = {str(item.get("item_id")): item for item in (blueprint_items or []) if isinstance(item, dict)}
    changed: list[dict[str, str]] = []
    seen_titles: dict[str, int] = {}
    for resource in resources or []:
        if not isinstance(resource, dict):
            continue
        resource_id = str(resource.get("blueprint_item_id") or resource.get("id") or "")
        for field in TEXT_FIELDS:
            value = resource.get(field)
            if isinstance(value, str) and value.strip():
                fixed = clean_text(value)
                if fixed != value:
                    resource[field] = fixed
                    changed.append({"id": resource_id, "field": field, "action": "清理 Markdown/空白"})
        title = resource.get("title")
        if not isinstance(title, str) or not title.strip():
            fallback = str((items.get(resource_id) or {}).get("title") or "").strip()
            if fallback:
                resource["title"] = fallback
                changed.append({"id": resource_id, "field": "title", "action": "用蓝图标题补齐空标题"})
        title = str(resource.get("title") or "").strip()
        if title:
            count = seen_titles.get(title, 0) + 1
            seen_titles[title] = count
            if count > 1:
                resource["title"] = f"{title}（{count}）"
                changed.append({"id": resource_id, "field": "title", "action": "重名标题加序号"})
    return resources, {"changed": changed, "changed_count": len(changed),
                       "note": "平台自动精修：只清理标题/描述格式与重名，不改教学内容。"}
