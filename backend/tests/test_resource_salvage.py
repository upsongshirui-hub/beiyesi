# -*- coding: utf-8 -*-
"""最后一公里救援测试：无歧义结构问题应被修正，歧义/内容问题不碰。"""
from app.resource_salvage import salvage_resources


def _item(**extra):
    return {"item_id": "quiz_1", "kind": "supporting", "template_id": "quiz",
            "source_block_ids": ["paragraph_1"], **extra}


def test_moves_nested_questions_and_normalizes_answers():
    value = {"resources": [{
        "id": "quiz_1", "blueprint_item_id": "quiz_1", "type": "quiz", "template_id": "quiz",
        "params": {"questions": [{"question": "题?", "options": ["甲", "乙"], "answer": "选项B",
                                  "explanation": "解析"}]},
    }]}
    fixed, notes = salvage_resources(value, [_item()])
    resource = fixed["resources"][0]
    assert isinstance(resource["questions"], list) and "params" not in resource
    assert resource["questions"][0]["answer"] == "B"
    assert resource["source_block_id"] == "paragraph_1"
    assert resource["template_version"] == "1" and resource["data_origin"] == "source"
    assert any("params.questions" in note for note in notes)


def test_answer_full_option_text_maps_to_letter():
    value = {"resources": [{"id": "quiz_1", "blueprint_item_id": "quiz_1", "type": "quiz", "template_id": "quiz",
                            "questions": [{"question": "?", "options": ["过去值", "未来值"],
                                           "answer": "未来值", "explanation": "解析"}],
                            "source_block_id": "paragraph_1", "template_version": "1", "data_origin": "source"}]}
    fixed, _ = salvage_resources(value, [_item()])
    assert fixed["resources"][0]["questions"][0]["answer"] == "B"


def test_ambiguous_or_missing_explanation_is_left_alone():
    value = {"resources": [{"id": "quiz_1", "blueprint_item_id": "quiz_1", "type": "quiz", "template_id": "quiz",
                            "questions": [{"question": "?", "options": ["甲", "乙"], "answer": "不知道"}]}]}
    fixed, _ = salvage_resources(value, [_item()])
    question = fixed["resources"][0]["questions"][0]
    assert question["answer"] == "不知道"
    assert "explanation" not in question, "缺解析属于内容问题，救援不能补"


def test_non_resource_payload_is_untouched():
    value = {"resources": "not a list"}
    fixed, notes = salvage_resources(value, [_item()])
    assert fixed == value and notes == []
