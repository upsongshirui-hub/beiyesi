# -*- coding: utf-8 -*-
"""缺口动作救援测试：来源不匹配的资源引用按真实条目重映射，不编造完成情况。"""
from app.lesson_pipeline import salvage_gap_resolution, validate_gap_resolution


def _blueprint():
    return {
        "pipeline_version": "design-review-v1", "source_document_version": "rev",
        "chapter_title": "示例", "items": [
            {"item_id": "item_a", "kind": "rich", "title": "A", "source_block_ids": ["b2"],
             "learning_question": "?", "template_id": "sir-v1", "inputs": ["x"], "computation": "c",
             "intermediate_outputs": ["i"], "outputs": ["o"], "feedback": "f",
             "test_cases": [{"name": "t", "parameter_changes_json": "{}", "expected_behavior": "e"}]},
            {"item_id": "item_b", "kind": "supporting", "title": "B", "source_block_ids": ["b1"],
             "learning_question": "?", "template_id": "chart-v1", "inputs": ["x"], "computation": "c",
             "intermediate_outputs": ["i"], "outputs": ["o"], "feedback": "f",
             "test_cases": [{"name": "t", "parameter_changes_json": "{}", "expected_behavior": "e"}]},
        ],
        "capability_gaps": [{"gap_index": 0, "title": "缺口", "source_block_ids": ["b1"]}],
    }


class _Qmd:
    def __getattr__(self, name):
        raise AttributeError(name)


def test_invalid_reference_is_remapped_to_source_matching_item():
    value = {"actions": [{"gap_index": 0, "action": "补图", "limitation": "缺模板", "resource_ids": ["item_a"]}],
             "additional_items": []}
    fixed, notes = salvage_gap_resolution(value, _Qmd(), _blueprint())
    assert fixed["actions"][0]["resource_ids"] == ["item_b"]
    assert notes and "重映射" in notes[0]


def test_unmatchable_reference_is_kept_for_review():
    blueprint = _blueprint()
    blueprint["items"] = [blueprint["items"][0]]
    value = {"actions": [{"gap_index": 0, "action": "补图", "limitation": "缺模板", "resource_ids": ["item_a"]}],
             "additional_items": []}
    fixed, notes = salvage_gap_resolution(value, _Qmd(), blueprint)
    # 无法匹配时如实披露：动作保留、不声称实现了资源（空 resource_ids）
    assert fixed["actions"][0]["resource_ids"] == []
    assert any("resource_ids 置空" in note for note in notes)
