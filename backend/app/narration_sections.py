"""小节切分：从已保存 QMD 中抽出可制作讲解的小节（二、三级标题及其内容）。"""
from __future__ import annotations

import hashlib
from typing import Any

from .core import AppError


def _content_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        text = value.get("text")
        if isinstance(text, str) and text.strip():
            return text
        if isinstance(value.get("inline"), list):
            return "".join(part.get("text", "") for part in value["inline"] if isinstance(part, dict))
        if isinstance(value.get("native_math"), list):
            return " ".join(item.get("linear_text_not_rendering", "") for item in value["native_math"])
        if isinstance(value.get("rows"), list):
            cells = []
            for row in value["rows"]:
                for cell in row if isinstance(row, list) else []:
                    if isinstance(cell, dict) and isinstance(cell.get("text"), str):
                        cells.append(cell["text"])
            return " ".join(cells)
        return ""
    return str(value)


def section_blocks(blocks: list[dict[str, Any]], section_block_id: str) -> list[dict[str, Any]]:
    """Return the heading block and everything until the next heading of the same or higher level."""
    index = next((i for i, block in enumerate(blocks) if block.get("block_id") == section_block_id), None)
    if index is None:
        raise AppError(404, "SECTION_NOT_FOUND", "所选小节不存在于当前课程")
    head = blocks[index]
    if head.get("block_type") != "heading":
        raise AppError(422, "SECTION_REQUIRED", "请选择一个小节标题作为讲解范围")
    level = head.get("heading_level") or 2
    result = [head]
    for block in blocks[index + 1:]:
        if block.get("block_type") == "heading" and (block.get("heading_level") or 2) <= level:
            break
        result.append(block)
    return result


def fingerprint(blocks: list[dict[str, Any]]) -> str:
    payload = []
    for block in blocks:
        # An attached rendering of this narration is an output, not a new
        # narration input. Including it would invalidate its own confirmed
        # script and schedule another paid generation on every video attach.
        if block.get("block_type") == "video":
            continue
        payload.append([block.get("block_id"), block.get("block_type"), _content_text(block.get("content"))])
    return hashlib.sha256(repr(payload).encode("utf-8")).hexdigest()


def section_image_paths(blocks: list[dict[str, Any]]) -> list[str]:
    paths: list[str] = []
    for block in blocks:
        content = block.get("content")
        if isinstance(content, dict) and isinstance(content.get("image_refs"), list):
            for ref in content["image_refs"]:
                if isinstance(ref, dict) and ref.get("asset_path") and not ref.get("external"):
                    paths.append(ref["asset_path"])
    return paths


def build_section_context(blocks: list[dict[str, Any]], section_block_id: str,
                          resources: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """组装给模型的输入：小节标题、正文段落、公式、表格、图注、图片资产 ID、本节交互实验标题。

    The same payload is shown to the teacher before生成, so the model never has to
    guess which blocks, images or experiments belong to the section.
    """
    chosen = section_blocks(blocks, section_block_id)
    head = chosen[0]
    texts: list[dict[str, Any]] = []
    figures: list[dict[str, Any]] = []
    formulas: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    for block in chosen[1:]:
        kind = block.get("block_type")
        content = _content_text(block.get("content"))
        if kind == "heading" and content.strip():
            texts.append({"block_id": block["block_id"], "text": f"（子标题）{content.strip()[:200]}"})
        elif kind == "paragraph" and content.strip():
            texts.append({"block_id": block["block_id"], "text": content.strip()[:2000]})
        elif kind == "formula":
            formulas.append({"block_id": block["block_id"], "text": content.strip()[:600]})
        elif kind == "figure":
            refs = [ref["asset_path"] for ref in (block.get("content") or {}).get("image_refs", [])
                    if isinstance(ref, dict) and ref.get("asset_path") and not ref.get("external")]
            figures.append({"block_id": block["block_id"], "caption": (block.get("content") or {}).get("caption", ""),
                            "assets": refs})
        elif kind == "table":
            tables.append({"block_id": block["block_id"], "preview": content.strip()[:800]})
    experiments = []
    for resource in (resources or []):
        if resource.get("type") == "experiment" and resource.get("source_block_id") in {b["block_id"] for b in chosen}:
            experiments.append({"title": resource.get("title", ""), "template_id": resource.get("template_id", "")})
    return {"section_block_id": section_block_id, "section_title": _content_text(head.get("content")),
            "heading_level": head.get("heading_level") or 2, "paragraphs": texts, "formulas": formulas,
            "figures": figures, "tables": tables, "experiments": experiments,
            "block_ids": [block["block_id"] for block in chosen]}

