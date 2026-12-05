"""Read-only source context for a lesson generated from selected sections."""
from __future__ import annotations

from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .qmd import QmdBlock


def prerequisite_blocks(item: dict[str, Any]) -> list[QmdBlock]:
    """Return preceding Python source cells separately from selected content.

    This is source context, not a second generation or an inferred dependency
    analysis: all preceding Python source cells are retained in original order.
    The lesson renderer labels the separate list as prerequisite code and only
    runs a cell after the learner requests it. No code is executed here.

    Inputs are the application's parsed store models. Returned blocks preserve
    their original IDs, source anchors, hashes and payloads, but are independent
    copies so preview construction cannot alter saved revisions or evidence.
    """
    # Local import keeps QMD's public item view free to call this helper without
    # creating an import cycle during application startup.
    from .qmd import build_qmd

    confirmation = item.get("confirmation")
    source = item.get("source")
    qmd = item.get("qmd") or item.get("confirmed_qmd")
    if (source is None or qmd is None or not qmd.blocks or confirmation is None or
            confirmation.include_full_text or not confirmation.selected_node_ids):
        return []

    # Reading a saved lesson must not apply newer generation gates to its
    # frozen selection. Only the first selected source position is needed here;
    # confirmation and new authoring still validate the complete scope.
    selected_ids = set(confirmation.selected_node_ids)
    first_selected = next((index for index, block in enumerate(source.blocks)
                           if block.block_id in selected_ids), None)
    if first_selected is None or first_selected == 0:
        return []

    # Reuse the canonical source-to-QMD conversion for code metadata, avoiding a
    # second representation that could lose indentation or source provenance.
    full_confirmation = confirmation.model_copy(update={"include_full_text": True, "selected_node_ids": []})
    full_source = build_qmd(source, full_confirmation)
    displayed_ids = {block.block_id for block in qmd.blocks}
    displayed_anchors = {anchor for block in qmd.blocks for anchor in block.source_anchor}
    result = []
    seen = set()
    for block in full_source.blocks[:first_selected]:
        content = block.content
        if (not isinstance(content, dict) or content.get("language") != "python" or
                content.get("code_role") != "source" or block.block_id in displayed_ids or
                block.block_id in seen or displayed_anchors.intersection(block.source_anchor)):
            continue
        result.append(block.model_copy(deep=True))
        seen.add(block.block_id)
    return result
