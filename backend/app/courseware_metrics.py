# -*- coding: utf-8 -*-
"""课件结构度量：把"精品密度"变成每份课件都能算出来的确定性指标。

阈值来自参考课件实测（第四章 7 个 QMD：每节 5–8 段代码、6–13 张图；第七章 16 段结构、
26 个滑块、33 个 SVG）。这里只用**结构信号**，不判断内容质量（内容质量靠评分卡与人工）。
"""
from __future__ import annotations

from typing import Any

# 每节密度下限（参考第四章的保守下限；低于就告警，不阻断）
SECTION_MIN = {
    "paragraph": 2,
    "visual": 1,      # 图/表/代码至少一种
}
# 导读/小结/习题/术语这类"总览型"小节，不按正文密度要求
OVERVIEW_TITLES = ("导读", "学习目标", "小结", "习题", "练习", "思考题", "拓展", "延伸", "术语", "目录", "参考文献")

# 章节级下限
CHAPTER_MIN = {
    "sections": 3,
    "figures": 3,
    "paragraphs": 8,
}


def _text_of(block: dict[str, Any]) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return str(content.get("text") or "")
    return ""


def _kind_of(block: dict[str, Any]) -> str:
    kind = str(block.get("block_type") or "")
    return kind if kind in {"heading", "paragraph", "table", "figure", "formula", "code"} else "paragraph"


def structure_metrics(qmd: Any) -> dict[str, Any]:
    """统计章节结构并给出密度告警（确定性、零模型调用）。"""
    data = qmd
    if not isinstance(data, dict):
        if hasattr(data, "model_dump"):
            data = data.model_dump()
        else:
            data = {"blocks": list(getattr(data, "blocks", []) or [])}
    blocks = [block.model_dump() if hasattr(block, "model_dump") else block for block in data.get("blocks") or []]

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    counts = {"heading": 0, "paragraph": 0, "table": 0, "figure": 0, "formula": 0, "code": 0}
    for block in blocks:
        kind = _kind_of(block)
        counts[kind] += 1
        if kind == "heading":
            current = {"title": _text_of(block)[:60], "paragraph": 0, "table": 0, "figure": 0,
                       "formula": 0, "code": 0}
            sections.append(current)
        elif current is not None:
            current[kind] += 1
    if not sections and blocks:
        sections.append({"title": str(data.get("chapter_title") or "正文"),
                         **{key: counts[key] for key in ("paragraph", "table", "figure", "formula", "code")}})

    warnings: list[str] = []
    for index, section in enumerate(sections, start=1):
        if any(word in (section["title"] or "") for word in OVERVIEW_TITLES):
            continue
        visual = section["figure"] + section["table"] + section["code"]
        if section["paragraph"] < SECTION_MIN["paragraph"]:
            warnings.append(f"第 {index} 节（{section['title'] or '未命名'}）只有 {section['paragraph']} 个段落，"
                            f"精品课件每节至少 {SECTION_MIN['paragraph']} 段实质内容")
        if visual < SECTION_MIN["visual"]:
            warnings.append(f"第 {index} 节（{section['title'] or '未命名'}）没有图/表/代码，"
                            "学生只能读文字，建议至少补一个呈现或交互")
        elif section["figure"] + section["table"] == 0 and section["code"] > 0:
            warnings.append(f"第 {index} 节只有代码没有图表，建议把运行结果用图/表呈现")
    body_sections = [s for s in sections if not any(word in (s["title"] or "") for word in OVERVIEW_TITLES)]
    if not body_sections:
        return {"sections": len(sections), "paragraphs": counts["paragraph"], "figures": counts["figure"],
                "tables": counts["table"], "formulas": counts["formula"], "code_blocks": counts["code"],
                "section_details": sections[:40], "warnings": [],
                "minimums": {"section": SECTION_MIN, "chapter": CHAPTER_MIN}}
    if len(body_sections) < CHAPTER_MIN["sections"]:
        warnings.append(f"本章只有 {len(body_sections)} 节正文，精品课件通常 ≥{CHAPTER_MIN['sections']} 节")
    if counts["figure"] < CHAPTER_MIN["figures"]:
        warnings.append(f"本章只有 {counts['figure']} 张图，参考课件每章 6–13 张（含表格时可放宽）")
    if counts["paragraph"] < CHAPTER_MIN["paragraphs"]:
        warnings.append(f"本章只有 {counts['paragraph']} 个段落，内容密度不足")

    return {
        "sections": len(sections),
        "paragraphs": counts["paragraph"], "figures": counts["figure"], "tables": counts["table"],
        "formulas": counts["formula"], "code_blocks": counts["code"],
        "section_details": sections[:40],
        "warnings": warnings[:12],
        "minimums": {"section": SECTION_MIN, "chapter": CHAPTER_MIN},
    }
