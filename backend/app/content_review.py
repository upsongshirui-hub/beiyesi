"""公开发布前的内容快检（T8.2）。

分两层，边界清楚：

1. **运营方规则（可选）**：词表与正则由平台维护者提供，路径见
   `CONTENT_REVIEW_RULES_PATH`。平台**不自带任何敏感词库**——那属于内容合规
   策略，应由运营方按所在辖区与业务范围维护。配了规则却读不出来时**失败关闭**，
   绝不静默放行。
2. **机械检查（始终开启）**：只查任何课件都不应出现的控制字符。不做语义判断，
   因此不会误伤正常的教学代码、公式或英文术语。

命中规则时只回报"第几条规则 / 在哪个字段"，**不回显命中的词**，避免把规则表
变成可探测的接口。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable

from .core import AppError

# 只扫正常长度的文本片段；超长字符串（内嵌 base64 等）跳过，避免把二进制当正文检查。
_MAX_SCAN_CHARS = 20_000
_MAX_FINDINGS = 50
_MAX_LIST_ITEMS = 2000
_MAX_DEPTH = 40
# 任何课件都不应出现：ASCII 控制字符（保留换行 \n 与制表符 \t）。
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def load_rules(path: str | None) -> dict[str, Any]:
    if not path:
        return {"configured": False, "blocked_words": [], "blocked_patterns": []}
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise AppError(500, "CONTENT_REVIEW_RULES_INVALID",
                       "内容快检规则文件无法读取或不是合法 JSON") from exc
    if not isinstance(raw, dict):
        raise AppError(500, "CONTENT_REVIEW_RULES_INVALID", "内容快检规则文件必须是 JSON 对象")
    words = [word for word in (raw.get("blocked_words") or [])
             if isinstance(word, str) and word.strip()]
    patterns = []
    for item in (raw.get("blocked_patterns") or []):
        if not isinstance(item, str) or not item:
            continue
        try:
            patterns.append(re.compile(item))
        except re.error as exc:
            raise AppError(500, "CONTENT_REVIEW_RULES_INVALID", "内容快检规则里存在非法正则") from exc
    return {"configured": True, "blocked_words": words, "blocked_patterns": patterns}


def _text_nodes(value: Any, path: str = "lesson", depth: int = 0) -> Iterable[tuple[str, str]]:
    if depth > _MAX_DEPTH:
        return
    if isinstance(value, str):
        if 0 < len(value) <= _MAX_SCAN_CHARS:
            yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _text_nodes(item, f"{path}.{key}", depth + 1)
    elif isinstance(value, list):
        for index, item in enumerate(value[:_MAX_LIST_ITEMS]):
            yield from _text_nodes(item, f"{path}[{index}]", depth + 1)


def review_lesson(lesson: dict[str, Any], *, rules_path: str | None) -> dict[str, Any]:
    """返回 {configured, scanned, passed, findings}；不做阻断决定，由调用方决定。"""
    rules = load_rules(rules_path)
    findings: list[dict[str, Any]] = []
    scanned = 0
    for path, text in _text_nodes(lesson):
        scanned += 1
        if _CONTROL_CHARS.search(text):
            findings.append({"kind": "control-character", "where": path,
                             "message": "包含不应出现在课件中的控制字符"})
        for index, word in enumerate(rules["blocked_words"]):
            if word in text:
                findings.append({"kind": "blocked-word", "rule": index, "where": path,
                                 "message": "命中运营方内容快检规则（词表第 %d 条）" % (index + 1)})
        for index, pattern in enumerate(rules["blocked_patterns"]):
            if pattern.search(text):
                findings.append({"kind": "blocked-pattern", "rule": index, "where": path,
                                 "message": "命中运营方内容快检规则（正则第 %d 条）" % (index + 1)})
        if len(findings) >= _MAX_FINDINGS:
            break
    return {"configured": rules["configured"], "scanned": scanned,
            "passed": not findings, "findings": findings[:_MAX_FINDINGS]}
