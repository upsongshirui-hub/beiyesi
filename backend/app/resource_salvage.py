# -*- coding: utf-8 -*-
"""资源候选的"最后一公里救援"：严格校验/修复都失败时，按确定性规则修正结构，避免整章白跑。

只在**契约修复轮仍失败**之后使用（strict-first）：正常流程不会静默吞掉模型错误。
只做无歧义的结构修正，不编造教学内容：
* 模型把 quiz 题目放进 params.questions → 移回顶层 questions；
* 选择题答案写成 "A." / "选项A" → 归一成 "A"；
* 缺 source_block_id → 用设计蓝图给该资源的第一个来源块；
* 缺 template_version / data_origin / origin / status → 补默认值；
* 仍不合格的解释类内容（如缺解析）**不补**，交给审核。
"""
from __future__ import annotations

import re
from typing import Any

_ANSWER = re.compile(r"^\s*(?:选项)?\s*([A-H])\s*[.．、)]?\s*$")


def _normalize_answer(value: Any, options: list[Any]) -> Any:
    if not isinstance(value, str):
        return value
    match = _ANSWER.match(value)
    if match:
        return match.group(1)
    text = value.strip()
    for index, option in enumerate(options or []):
        if isinstance(option, str) and option.strip() and text == option.strip():
            return chr(ord("A") + index)
    return value


def salvage_resources(value: Any, items: list[dict[str, Any]]) -> tuple[Any, list[str]]:
    """就地修正资源结构；返回 (value, 修正说明)。不做内容创作。"""
    if not isinstance(value, dict) or not isinstance(value.get("resources"), list):
        return value, []
    by_item = {str(item.get("item_id")): item for item in (items or []) if isinstance(item, dict)}
    notes: list[str] = []
    for index, resource in enumerate(value["resources"]):
        if not isinstance(resource, dict):
            continue
        item = by_item.get(str(resource.get("blueprint_item_id") or "")) or {}
        params = resource.get("params")
        if isinstance(params, dict):
            nested = params.pop("questions", None)
            if isinstance(nested, list) and not isinstance(resource.get("questions"), list):
                resource["questions"] = nested
                notes.append(f"resources[{index}] 把 params.questions 移回顶层 questions")
            if not params:
                resource.pop("params", None)
        questions = resource.get("questions")
        if isinstance(questions, list):
            for question in questions:
                if isinstance(question, dict):
                    options = question.get("options") if isinstance(question.get("options"), list) else []
                    question["answer"] = _normalize_answer(question.get("answer"), options)
        source_refs = item.get("source_block_ids") if isinstance(item.get("source_block_ids"), list) else []
        if not resource.get("source_block_id") and source_refs:
            resource["source_block_id"] = source_refs[0]
            notes.append(f"resources[{index}] 用蓝图来源块补齐 source_block_id")
        if not resource.get("template_version"):
            resource["template_version"] = "1"
        if not resource.get("data_origin"):
            resource["data_origin"] = "source" if item.get("kind") == "supporting" else "teaching-simulation"
        if not resource.get("origin"):
            resource["origin"] = "ai"
        if not resource.get("status"):
            resource["status"] = "candidate"
    return value, notes
