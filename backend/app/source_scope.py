"""Keep confirmed section boundaries explicit without rewriting Word headings."""
from __future__ import annotations

import re
from typing import Any

from .core import AppError


def selected_source_ranges(source, confirmation) -> list[tuple[int, int]]:
    """Return half-open source intervals under the existing heading policy."""
    if confirmation.include_full_text:
        return [(0, len(source.blocks))] if source.blocks else []
    selected = set(confirmation.selected_node_ids)
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    active_level: int | None = None
    for index, block in enumerate(source.blocks):
        if (start is not None and block.block_type == "heading" and block.outline_level is not None
                and active_level is not None and block.outline_level <= active_level):
            ranges.append((start, index))
            start, active_level = None, None
        if block.block_id in selected and start is None:
            start, active_level = index, block.outline_level
    if start is not None:
        ranges.append((start, len(source.blocks)))
    return ranges


def _title_number(block) -> tuple[int, ...] | None:
    if block.block_type not in {"heading", "paragraph"}:
        return None
    if block.payload.get("source_role") == "table_of_contents":
        return None
    text = block.text.strip()
    if len(text) > 120 or "\n" in text or re.search(r"[。；;！!？?\t]", text):
        return None
    match = re.fullmatch(
        r"(\d{1,3}(?:[.．]\d{1,3})+)(?:[\s、:：]+(\S.*)|([\u3400-\u9fff]\S*))", text)
    if not match:
        return None
    title = match[2] or match[3]
    if not any(character.isalpha() for character in title):
        return None  # A numeric data row is not a heading.
    if block.block_type == "paragraph" and re.match(
            r"^(?:(?:小?节|章|部分)\s*)?(?:中(?:的|所|已|介绍|讨论|给出|说明|使用)|"
            r"里(?:的|所)|内(?:的|所)|所(?:述|示)|的(?:方法|内容|结果|定义|结论))", title):
        return None  # A reference to another section remains selected prose.
    return tuple(int(part) for part in match[1].replace("．", ".").split("."))


def validate_selected_scope(source, confirmation, ranges: list[tuple[int, int]]) -> None:
    """Reject a likely swallowed sibling; never silently change its hierarchy."""
    if confirmation.include_full_text:
        return
    selected = set(confirmation.selected_node_ids)
    explicit_levels = source.summary.get("directory_level_overrides", {})
    for start, end in ranges:
        root = source.blocks[start]
        root_number = _title_number(root)
        if root_number is None:
            continue  # An unnumbered/custom directory remains authoritative.
        authorized = [_title_number(block) for block in source.blocks[start:end]
                      if block.block_id in selected or block.block_id in explicit_levels
                      or block.source_anchor.startswith("teacher:")]
        authorized = [number for number in authorized if number is not None]
        for block in source.blocks[start + 1:end]:
            number = _title_number(block)
            if number is None or block.block_id in selected:
                continue
            if any(number[:len(parent)] == parent for parent in authorized):
                continue
            # An explicit teacher hierarchy is allowed to differ from numbering.
            # Renaming alone is not a hierarchy confirmation.
            if block.block_id in explicit_levels or block.source_anchor.startswith("teacher:"):
                continue
            missing_heading = block.block_type != "heading"
            reason = "unrecognized_numbered_heading" if missing_heading else "numbering_level_conflict"
            action = ("请将该标题在原 Word 中设置为正确的标题样式后重新导入。" if missing_heading else
                      "请在目录编辑中将该标题调整为正确的同级或上级层级，应用后重新确认范围。")
            raise AppError(422, "SOURCE_SCOPE_AMBIGUOUS",
                           f"所选小节《{root.text}》中出现疑似其他小节《{block.text}》，范围尚不明确。" + action,
                           {"selected_node_id": root.block_id, "selected_title": root.text,
                            "candidate_block_id": block.block_id, "candidate_title": block.text,
                            "candidate_level": block.outline_level, "reason": reason})


def source_scope_summary(source, confirmation, qmd) -> dict[str, Any]:
    """Describe the actual frozen blocks for the confirmation and job views."""
    included = {block.block_id for block in qmd.blocks}
    ranges = selected_source_ranges(source, confirmation)
    spans = []
    titles = []
    for start, end in ranges:
        blocks = [block for block in source.blocks[start:end] if block.block_id in included]
        if not blocks:
            continue
        first, last = blocks[0], blocks[-1]
        next_heading = source.blocks[end] if end < len(source.blocks) else None
        spans.append({"start_block_id": first.block_id, "start_title": first.text,
                      "end_block_id": last.block_id,
                      "next_heading_block_id": next_heading.block_id if next_heading else None,
                      "next_heading_title": next_heading.text if next_heading else None})
        if not confirmation.include_full_text:
            titles.append(first.text)
    return {"include_full_text": confirmation.include_full_text,
            "selected_titles": titles, "selected_block_count": len(qmd.blocks),
            "first_block_id": qmd.blocks[0].block_id if qmd.blocks else None,
            "last_block_id": qmd.blocks[-1].block_id if qmd.blocks else None,
            "ranges": spans}
