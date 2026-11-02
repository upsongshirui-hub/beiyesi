# -*- coding: utf-8 -*-
"""规划救援测试：同一小节同类核心实验超 2 个时合并，且不丢来源覆盖。"""
from types import SimpleNamespace

from app.lesson_pipeline import salvage_blueprint_items


def _qmd():
    return SimpleNamespace(blocks=[
        SimpleNamespace(block_id="h1", block_type="heading"),
        SimpleNamespace(block_id="b1", block_type="paragraph"),
        SimpleNamespace(block_id="b2", block_type="paragraph"),
        SimpleNamespace(block_id="b3", block_type="paragraph"),
    ])


def _item(item_id, refs, template="regression-lab-v1"):
    return {"item_id": item_id, "kind": "rich", "title": item_id, "template_id": template,
            "source_block_ids": refs}


def test_merges_extra_core_experiments_and_keeps_source_coverage():
    blueprint = {"items": [_item("a", ["b1"]), _item("b", ["b2"]), _item("c", ["b3"])], "capability_gaps": []}
    fixed, notes = salvage_blueprint_items(blueprint, _qmd())
    assert len(fixed["items"]) == 2 and notes
    merged_refs = {ref for item in fixed["items"] for ref in item["source_block_ids"]}
    assert merged_refs == {"b1", "b2", "b3"}
    assert all(item["kind"] == "rich" for item in fixed["items"])


def test_two_or_fewer_items_are_untouched():
    blueprint = {"items": [_item("a", ["b1"]), _item("b", ["b2"])], "capability_gaps": []}
    fixed, notes = salvage_blueprint_items(blueprint, _qmd())
    assert fixed == blueprint and notes == []
