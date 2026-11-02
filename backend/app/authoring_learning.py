"""Internal design memory: reference methods -> content match -> verified reuse.

Runs inside authoring; no teacher upload workflow or autonomous code installation.
Patterns describe teaching methods, while the renderer registry remains authoritative.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .interaction_planner import profile_blocks

PATTERNS_FILE = Path(__file__).resolve().parents[2] / "docs/skills/interactive-courseware/references/design-patterns.json"


def _text(block: dict[str, Any]) -> str:
    value = block.get("content", "")
    if isinstance(value, dict):
        return str(value.get("text") or value.get("latex") or "")
    return str(value)


def match_reference_methods(blocks: list[dict[str, Any]], *, max_chars: int = 6500) -> list[dict[str, Any]]:
    """Select methods by current section content, retaining source and limitations."""
    try:
        catalog = json.loads(PATTERNS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    sections: list[list[dict[str, Any]]] = []
    for block in blocks:
        if block.get("block_type") == "heading" or not sections:
            sections.append([])
        sections[-1].append(block)
    selected = []
    seen = {}
    for section in sections:
        text = " ".join(_text(b) for b in section).lower()
        candidates = []
        for pattern in catalog.get("patterns", []):
            hits = [word for word in pattern["keywords"] if word.lower() in text]
            if hits:
                candidates.append((len(hits), pattern["pattern_id"], pattern))
        for _, key, pattern in sorted(candidates, key=lambda row: (-row[0], row[1]))[:2]:
            if key in seen:
                entry = seen[key]
                old = entry["matched_source_block_ids"]
                combined = list(dict.fromkeys(old + [b["block_id"] for b in section if b.get("block_id")]))[:12]
                entry["matched_source_block_ids"] = combined
                if len(json.dumps(selected, ensure_ascii=False)) > max_chars:
                    entry["matched_source_block_ids"] = old
                continue
            entry = {**pattern, "matched_source_block_ids": [b["block_id"] for b in section if b.get("block_id")][:12],
                     "reference_status": "design_method_only"}
            entry["snapshot_sha256"] = hashlib.sha256(json.dumps(pattern, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            if len(json.dumps(selected + [entry], ensure_ascii=False)) <= max_chars:
                selected.append(entry)
                seen[key] = entry
    return selected


def match_planning_methods(blocks: list[dict[str, Any]], context: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Match full source text for this planning chunk, even when prompts truncate it."""
    ids = {block.get("block_id") for block in context if block.get("block_id")}
    return match_reference_methods([block for block in blocks if block.get("block_id") in ids])


def distill_recipe(resource: dict[str, Any]) -> dict[str, Any]:
    """Learn the reviewed design, rather than simply memorizing old numeric params."""
    design = resource.get("design") or {}
    if not isinstance(design, dict):
        return {}
    def short(value, size=260):
        return str(value or "")[:size]
    question = design.get("learning_question") or resource.get("learning_question")
    if not question or not design.get("computation"):
        return {}
    features = profile_blocks([{"content": " ".join(short(design.get(k)) for k in
        ("title", "learning_question", "computation", "feedback"))}])["features"]
    return {"learning_question": short(question),
            "content_features": sorted(features),
            "student_actions": [short(x, 100) for x in design.get("inputs", [])[:5]],
            "mechanism": short(design.get("computation")),
            "visible_results": [short(x, 80) for x in design.get("outputs", [])[:5]],
            "explanation": short(design.get("feedback")),
            "transfer_checks": [short(x.get("expected_behavior"), 160)
                                for x in design.get("test_cases", [])[:3] if isinstance(x, dict)],
            "reuse_rule": "迁移问题—操作—结果—解释的设计；重新绑定当前教材来源、数据和验证用例。"}
