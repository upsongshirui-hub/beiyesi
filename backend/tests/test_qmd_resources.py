"""Topic selection, provenance and runtime bounds for registered interactions."""
from copy import deepcopy

import pytest

from app.qmd import (QmdBlock, QmdDocument, _local_resources, _supplement_resources,
                     _template_resources, _validate_resources)


def document(*headings, title="课堂教材"):
    return QmdDocument(source_document_version="fixture", chapter_title=title, blocks=[
        QmdBlock(block_id=f"heading_{i}", block_type="heading", content=text,
                 heading_level=1 if i == 0 else 3, source_anchor=[f"fixture:p{i}"])
        for i, text in enumerate(headings)])


CHAPTER6 = document("第6章 时间序列预测", "\t6.4.1 简单移动平均（SMA）\t18",
                    "6.1.1 识别趋势、季节性与不规则波动", "6.4 移动平均与指数平滑方法族",
                    "6.4.1 简单移动平均（SMA）与窗口选择", "6.4.2 简单指数平滑（SES）")
CHAPTER6.blocks[3].heading_level = 2
OUTPUTS = ["interactive_content", "experiment", "quiz"]


def test_templates_are_usable_and_anchored_to_specific_chapter6_topics():
    payload = _local_resources(CHAPTER6, OUTPUTS)
    candidates = [r for r in payload["resources"] if r["origin"] == "template"]
    assert not _validate_resources({"resources": candidates}, CHAPTER6)
    experiments = {r["template_id"]: r for r in candidates if r["type"] == "experiment"}
    assert experiments["sma-v1"]["source_block_id"] == "heading_4"
    assert experiments["ses-v1"]["source_block_id"] == "heading_5"
    chart = next(r for r in candidates if r.get("template_id") == "chart-v1")
    assert chart["source_block_id"] == "heading_2"
    assert len(chart["params"]["series"]) == 3
    assert all(r["questions"] for r in candidates if r["type"] == "quiz")
    assert all(r["needs_review"] and r["status"] == "candidate" for r in candidates)
    assert all(r["data_origin"] == "teaching-simulation" and "非教材原始数据" in r["description"]
               for r in candidates if r.get("template_id"))
    canonical = [r for r in payload["resources"] if r["origin"] != "template"]
    assert len(canonical) == len(CHAPTER6.blocks)
    assert all("template_id" not in r and r["content"] == CHAPTER6.blocks[i].content for i, r in enumerate(canonical))


def test_network_templates_match_chapter8_without_unrelated_sma_or_sir():
    qmd = document("第8章 网络与系统性风险", "8.2.2 网络的描述性统计", "8.4.1 结构中心性", "8.6 银行违约传染")
    candidates = _template_resources(qmd, OUTPUTS)
    assert not _validate_resources({"resources": candidates}, qmd)
    assert {r.get("template_id") for r in candidates if r.get("template_id")} == {"network-degree-v1", "chart-v1"}
    assert all(r["source_block_id"] == "heading_1" for r in candidates)
    assert all("拖动" not in r["description"] for r in candidates)
    assert any(r.get("questions") for r in candidates)


@pytest.mark.parametrize("headings,title", [
    (("古代文学", "唐诗的意象", "宋词的韵律"), "时间序列预测课程"),
    (("计算机基础", "网络协议与文件传输", "Word排版"), "网络"),
    (("ARIMA", "移动平均模型 MA(q)：冲击的记忆"), "时间序列预测"),
])
def test_unrelated_material_never_gets_generic_forecasting_or_network_labs(headings, title):
    assert not _template_resources(document(*headings, title=title), OUTPUTS)


def test_sir_only_appears_with_source_model_and_has_valid_numeric_config():
    qmd = document("传播建模", "SIR 模型：易感、感染与恢复")
    candidates = _template_resources(qmd, OUTPUTS)
    assert [r["template_id"] for r in candidates if r.get("template_id")] == ["sir-v1"]
    assert not _validate_resources({"resources": candidates}, qmd)


def test_supplement_keeps_existing_experiment_and_fills_missing_topics():
    existing = [{"id": "model_sma", "type": "experiment", "template_id": "sma-v1",
                 "template_version": "1", "params": {"values": [5, 8], "window": 2},
                 "origin": "ai", "source_block_id": "heading_3"}]
    before = deepcopy(existing)
    candidates = _supplement_resources(CHAPTER6, OUTPUTS, existing)
    assert existing == before
    assert not any(r.get("template_id") == "sma-v1" for r in candidates)
    assert any(r.get("template_id") == "ses-v1" for r in candidates)
    assert all(r["origin"] == "template" for r in candidates)


def test_requested_output_scope_is_respected():
    assert all(r["type"] == "quiz" for r in _template_resources(CHAPTER6, ["quiz"]))
    assert all(r["type"] == "interactive_content" for r in _template_resources(CHAPTER6, ["interactive_content"]))


@pytest.mark.parametrize("template,params,valid", [
    ("chart-v1", {"values": [1, 2], "labels": ["一", "二"]}, True),
    ("chart-v1", {"series": [{"name": "甲", "values": [1, 2]}, {"name": "乙", "values": [3, 4]}]}, True),
    ("chart-v1", {"values": [1, 2], "labels": ["一"]}, False),
    ("chart-v1", {"values": [1, float("nan")]}, False),
    ("chart-v1", {"values": [1, float("inf")]}, False),
    ("chart-v1", {"values": [True, 2]}, False),
    ("chart-v1", {"values": [1, 10 ** 400]}, False),
    ("chart-v1", {"series": [{"name": "甲", "values": [1, 2]}, {"name": "乙", "values": [1, 2, 3]}]}, False),
    ("chart-v1", {"values": [1, 2], "chart_type": []}, False),
    ("chart-v1", {"series": "invalid"}, False),
    ("sir-v1", {"population": 500, "initial_infected": 10, "beta": .3, "gamma": .1, "days": 60}, True),
    ("sir-v1", {"population": 20, "initial_infected": 20}, False),
    ("sir-v1", {"population": 2, "initial_infected": 1, "days": 1}, True),
    ("sir-v1", {"beta": float("nan")}, False),
    ("sir-v1", {"beta": 10 ** 400}, False),
    ("sir-v1", {"gamma": 0}, False),
    ("sir-v1", {"days": 366}, False),
    ("sir-v1", {"population": True}, False),
    ("unregistered-v1", {}, False),
])
def test_interactive_registry_rejects_invalid_parameters(template, params, valid):
    qmd = document("参考来源")
    resource = {"type": "interactive_content", "source_block_id": "heading_0",
                "template_id": template, "template_version": "1", "params": params}
    assert bool(_validate_resources({"resources": [resource]}, qmd)) is not valid


def test_interactive_config_cannot_hide_executable_content():
    resource = {"type": "interactive_content", "source_block_id": "heading_0",
                "template_id": "chart-v1", "template_version": "1", "params": {
                    "values": [1, 2], "nested": {"python": "print('not allowed')"}}}
    errors = _validate_resources({"resources": [resource]}, document("参考来源"))
    assert any("executable" in error for error in errors)
