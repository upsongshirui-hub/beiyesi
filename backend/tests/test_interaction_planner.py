# -*- coding: utf-8 -*-
"""交互判断器 v2 测试：内容 → 模式组合 → 交互配方，含出新与交付底线。"""
from app.interaction_planner import (AVAILABLE_TEMPLATES, PATTERNS, interaction_vocabulary_prompt,
                                     pending_suggestions, plan_sections, profile_blocks,
                                     recommend_section)


def _block(kind, text):
    return {"block_id": f"b{abs(hash((kind, text))) % 10000}", "block_type": kind, "content": text}


def test_time_series_section_gets_forecast_lab_and_can_also_suggest_animation():
    blocks = [
        _block("heading", "6.2 移动平均与指数平滑"),
        _block("paragraph", "2019 年销量 120，2020 年 135，2021 年 150，2022 年 168，要求预测下一年的趋势。"),
        _block("paragraph", "序列存在明显趋势，需要比较不同窗口的预测误差。"),
    ]
    profile = profile_blocks(blocks)
    assert {"time_series", "numeric_series", "trend"} <= profile["features"]
    recipes = recommend_section(profile["features"])
    patterns = [row["pattern"] for row in recipes]
    assert "forecast-lab" in patterns
    assert any(row["available"] for row in recipes), "每节至少要有一个可交付交互"
    pending = pending_suggestions(profile["features"])
    assert any(row["pattern"] in {"chart-animate", "timeline-play"} for row in pending)


def test_propagation_section_gets_sir_and_drag_network_hint():
    blocks = [
        _block("heading", "8.3 系统性风险与传染病模型"),
        _block("paragraph", "风险沿银行间网络传染，节点违约会级联扩散，需要观察传播阈值。"),
    ]
    profile = profile_blocks(blocks)
    assert {"network", "propagation"} <= profile["features"]
    recipes = recommend_section(profile["features"])
    assert recipes[0]["pattern"] == "sir-lab"
    pending = pending_suggestions(profile["features"])
    assert any(row["pattern"] == "network-drag" for row in pending)


def test_text_section_gets_text_lab():
    profile = profile_blocks([
        _block("heading", "7.5 情感分析"),
        _block("paragraph", "给定一段语料与情感词典，分词后统计词频并计算语调，观察文本情感。"),
    ])
    recipes = recommend_section(profile["features"])
    assert recipes[0]["pattern"] == "text-lab"


def test_code_section_prefers_code_run_and_keeps_a_deliverable_fallback():
    profile = profile_blocks([
        _block("heading", "4.1 用 Python 做预测"),
        _block("paragraph", "运行下面 Python 代码，算法会迭代求解并输出结果；改一行代码看输出变化。"),
        _block("code", "import numpy as np\nprint(np.polyfit(x, y, 3))"),
    ])
    assert "code" in profile["features"] and "algorithm" in profile["features"]
    recipes = recommend_section(profile["features"])
    assert any(row["pattern"] == "code-run" for row in recipes)
    assert any(row["available"] for row in recipes), "待建渲染器不能作为唯一交付"


def test_formula_section_suggests_slider_but_still_ships_chart_or_quiz():
    profile = profile_blocks([
        _block("heading", "4.2 惩罚约束"),
        _block("paragraph", "公式表明惩罚强度越大，回归系数越接近零，推导见定理。"),
        _block("formula", r"\hat\beta = \arg\min ||y-X\beta||^2 + \lambda||\beta||_1"),
    ])
    assert "formula" in profile["features"]
    pending = pending_suggestions(profile["features"])
    assert any(row["pattern"] == "chart-slider" and row["available"] is False for row in pending)
    recipes = recommend_section(profile["features"])
    assert all(row["template"] is None or row["template"] in AVAILABLE_TEMPLATES for row in recipes)
    assert any(row["available"] for row in recipes), "公式节也必须有一个可交付兜底"


def test_plan_sections_tracks_coverage_diversity_and_novelty():
    sections = [
        {"section_id": "s1", "title": "时间序列", "blocks": [
            _block("paragraph", "2020 年 100，2021 年 120，2022 年 135，趋势明显，预测下一年。")]},
        {"section_id": "s2", "title": "网络传播", "blocks": [
            _block("paragraph", "风险在网络节点间级联传播，传染阈值决定扩散范围。")]},
        {"section_id": "s3", "title": "空小节", "blocks": [_block("paragraph", "无。")]},
    ]
    plan = plan_sections(sections)
    assert plan["total_sections"] == 3 and plan["covered_sections"] == 2
    assert plan["warnings"] and "s3" in plan["warnings"][0]
    assert plan["distinct_patterns"] >= 2
    assert set(plan["modes_used"]) & {"operate", "animate"}
    for row in plan["plans"]:
        for recipe in row["recipes"]:
            assert recipe["pattern"] in PATTERNS


def test_vocabulary_prompt_teaches_modes_and_composition():
    text = interaction_vocabulary_prompt()
    for keyword in ("show", "animate", "operate", "assess", "explain"):
        assert keyword in text
    assert "forecast-lab" in text and "code-run" in text
    assert "不能冒充可计算实验" in text
    assert "组合" in text
