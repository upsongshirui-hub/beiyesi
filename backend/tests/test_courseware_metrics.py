# -*- coding: utf-8 -*-
"""结构度量测试：密度告警必须来自结构信号，而不是感觉。"""
from types import SimpleNamespace

from app.courseware_metrics import structure_metrics


def _block(kind, text="正文内容"):
    return {"block_id": f"{kind}_{text[:4]}", "block_type": kind, "content": {"text": text}}


def test_rich_chapter_has_no_density_warnings():
    blocks = []
    for index in range(3):
        blocks.append(_block("heading", f"第{index + 1}节 主题"))
        blocks += [_block("paragraph", "第一段解释。"), _block("paragraph", "第二段例子。"),
                   _block("figure", "图注")]
    blocks += [_block("heading", "小结"), _block("paragraph", "回顾。"), _block("paragraph", "练习。"), _block("table", "表")]
    report = structure_metrics({"blocks": blocks})
    assert report["sections"] == 4
    assert report["figures"] == 3
    assert report["warnings"] == [], report["warnings"]


def test_sparse_chapter_warns_about_missing_content_and_visuals():
    report = structure_metrics({"blocks": [
        _block("heading", "只有标题"),
        _block("paragraph", "一句话。"),
    ]})
    text = " ".join(report["warnings"])
    assert "段落" in text and "图/表/代码" in text
    assert report["sections"] == 1


def test_formula_and_code_counts_are_reported_separately():
    report = structure_metrics({"blocks": [
        _block("heading", "公式节"), _block("paragraph", "推导如下。"), _block("paragraph", "结论。"),
        _block("formula", "y = ax + b"), _block("code", "print(1)"),
    ]})
    assert report["formulas"] == 1 and report["code_blocks"] == 1
    assert report["paragraphs"] == 2


def test_accepts_qmd_document_objects():
    document = SimpleNamespace(blocks=[],
                               model_dump=lambda: {"blocks": [_block("heading", "标题"), _block("paragraph", "一"),
                                                              _block("paragraph", "二"),
                                                              _block("figure", "图")]})
    report = structure_metrics(document)
    assert report["sections"] == 1 and report["figures"] == 1

def test_overview_sections_are_exempt_from_density_warnings():
    report = structure_metrics({"blocks": [
        _block("heading", "本章导读与学习目标"), _block("paragraph", "一段导读。"),
        _block("heading", "章尾小结"), _block("paragraph", "一段小结。"),
    ]})
    assert report["warnings"] == [], report["warnings"]
    # 纯总览文件（章首/章尾单独成文）不应按正文密度告警
    assert report["sections"] == 2
