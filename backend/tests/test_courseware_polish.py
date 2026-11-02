# -*- coding: utf-8 -*-
"""自动精修测试：平台自己修格式/空标题，不把核对工作推给教师。"""
from app.courseware_polish import clean_text, polish_resources


def test_empty_title_is_filled_from_blueprint():
    resources = [{"id": "r1", "blueprint_item_id": "item_1", "title": "  ", "type": "experiment"}]
    items = [{"item_id": "item_1", "title": "窗口与回测误差"}]
    fixed, report = polish_resources(resources, items)
    assert fixed[0]["title"] == "窗口与回测误差"
    assert report["changed_count"] == 1


def test_markdown_and_spaces_are_cleaned_from_titles_and_descriptions():
    resources = [{"id": "r1", "title": "### 第 4 节  **回归**", "description": "看  `R²`  与残差"}]
    fixed, report = polish_resources(resources)
    assert fixed[0]["title"] == "第 4 节 回归"
    assert fixed[0]["description"] == "看 R² 与残差"
    assert report["changed_count"] == 2


def test_duplicate_titles_get_sequence_numbers():
    resources = [{"id": "r1", "title": "随堂测验"}, {"id": "r2", "title": "随堂测验"}]
    fixed, report = polish_resources(resources)
    assert fixed[0]["title"] == "随堂测验"
    assert fixed[1]["title"] == "随堂测验（2）"


def test_clean_resources_are_left_untouched():
    resources = [{"id": "r1", "title": "回归实验", "description": "拖动数据点看斜率。"}]
    fixed, report = polish_resources(resources)
    assert fixed[0]["title"] == "回归实验" and report["changed_count"] == 0


def test_clean_text_keeps_plain_content():
    assert clean_text("普通句子，没有格式。") == "普通句子，没有格式。"
