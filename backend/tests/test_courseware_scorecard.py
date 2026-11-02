# -*- coding: utf-8 -*-
"""课件质量评分卡（backend/app/courseware_scorecard.py）的守卫测试。

这些测试守住三件事：

1. **评分卡不依赖模型且确定**：同一 job 两次打分必须一致、可 JSON 序列化；
2. **阻断项真的能阻断**：学生端渲染不了的模板、任务项与资源对不上、终审 reject
   等必须把结论打成 blocked，而不是只扣分；
3. **常量与生成注册表不漂移**：评分卡里复制的模板清单必须和
   ``lesson_pipeline.generation_registry()`` 一致（否则评分是假的）。
"""
from __future__ import annotations

import copy
import json

from app.courseware_scorecard import (
    ENABLED_TEMPLATES,
    RICH_TEMPLATES,
    render_markdown,
    score_job,
)


def _blocks() -> list[dict]:
    return [
        {"block_id": "b1", "block_type": "heading", "text": "一、预测"},
        {"block_id": "b2", "block_type": "paragraph", "text": "移动平均与预测。"},
        {"block_id": "b3", "block_type": "heading", "text": "二、拟合"},
        {"block_id": "b4", "block_type": "paragraph", "text": "最小二乘与残差。"},
        {"block_id": "b5", "block_type": "paragraph", "text": "辅助图表数据。"},
        {"block_id": "b6", "block_type": "paragraph", "text": "测验来源一。"},
        {"block_id": "b7", "block_type": "paragraph", "text": "测验来源二。"},
    ]


def _item(item_id: str, kind: str, template: str, refs: list[str]) -> dict:
    return {
        "item_id": item_id,
        "kind": kind,
        "title": f"活动 {item_id}",
        "source_block_ids": refs,
        "learning_question": "这一节最想让学生搞懂什么？",
        "template_id": template,
        "inputs": ["参数一", "参数二"],
        "computation": "使用受控算法计算中间量与结果。",
        "intermediate_outputs": ["中间量"],
        "outputs": ["结果"],
        "feedback": "改变输入后观察结果变化。",
        "test_cases": [{"name": "改变一个输入", "parameter_changes_json": "{}", "expected_behavior": "结果变化"}],
    }


def _resource(item: dict, *, questions: int = 2) -> dict:
    template = item["template_id"]
    row = {
        "id": item["item_id"],
        "blueprint_item_id": item["item_id"],
        "type": "quiz" if template == "quiz" else ("experiment" if item["kind"] == "rich" else "interactive_content"),
        "title": item["title"],
        "source_block_id": item["source_block_ids"][0],
        "source_block_ids": list(item["source_block_ids"]),
        "template_id": template,
        "template_version": "1",
        "origin": "ai",
        "status": "candidate",
        "data_origin": "teaching-simulation",
        "description": "说明",
    }
    if template == "quiz":
        row["questions"] = [
            {
                "question": f"第 {index + 1} 题",
                "options": ["选项 A", "选项 B", "选项 C", "选项 D"],
                "answer": "A",
                "explanation": "因为来源正文这样写。",
            }
            for index in range(questions)
        ]
    else:
        row["params"] = {"values": [1, 2, 3]}
    return row


def _good_job() -> dict:
    items = [
        _item("forecast-1", "rich", "forecast-lab-v1", ["b2"]),
        _item("regression-1", "rich", "regression-lab-v1", ["b4"]),
        _item("chart-1", "supporting", "chart-v1", ["b5"]),
        _item("quiz-1", "supporting", "quiz", ["b6", "b7"]),
    ]
    resources = [_resource(item) for item in items]
    execution_items = [
        {
            "item_id": item["item_id"],
            "status": "passed" if item["kind"] == "rich" else "supporting_resource",
            "tested_runtime": "registered-python-reference",
            "browser_ui_tested": item["kind"] == "rich",
            "errors": [],
            "design_cases": [
                {"name": "默认", "status": "executed"},
                {"name": "改参", "status": "executed"},
            ],
        }
        for item in items
    ]
    return {
        "job_id": "job_fixture_good",
        "operation": "qmd_to_resources",
        "status": "succeeded",
        "stage": "complete",
        "pipeline_version": "design-review-v1",
        "registry_version": "teaching-interactions-v1",
        "rules_sha256": "fixture-rules-hash",
        "created_at": "2026-10-18T00:00:00+00:00",
        "completed_at": "2026-10-18T00:12:00+00:00",
        "result": {
            "revision_id": "rev_fixture",
            "blocks": _blocks(),
            "resources": resources,
            "generation_evidence": {
                "design_blueprint": {
                    "chapter_title": "时间序列测试章",
                    "items": items,
                    "capability_gaps": [],
                },
                "execution_report": {"passed": True, "items": execution_items},
                "review_report": {"verdict": "pass", "issues": [], "resolved_issues": []},
                "final_review_report": {"verdict": "pass", "issues": [], "resolved_issues": []},
                "revision_report": {"performed": False, "rounds": [], "max_revision_rounds": 2,
                                    "final_verdict": "pass"},
                "preset": {"id": "undergrad-standard", "resource_target": {"min": 4, "max": 8}},
                "delivery": {"status": "editable", "content_review_passed": True},
            },
        },
        "pipeline_usage": [
            {"stage": "planning", "total_tokens": 50000, "reused_checkpoint": False},
            {"stage": "drafting", "total_tokens": 50000, "reused_checkpoint": False},
        ],
        "stage_evidence": [{"stage": name} for name in
                           ("planning", "planning_supplement", "gap_resolution", "drafting",
                            "executing", "reviewing", "revising", "final_review")],
        "pipeline_validation_events": [],
    }


def test_a_good_job_scores_high_and_is_not_blocked():
    report = score_job(_good_job())
    assert report["blocked"] is False, report["blockers"]
    assert report["total"] >= 90, report
    assert report["grade"] in {"A", "B"}
    assert [row["score"] for row in report["dimensions"]] == [15.0, 15.0, 20.0, 15.0, 20.0, 15.0]


def test_scoring_is_deterministic_and_json_serializable():
    job = _good_job()
    first = score_job(copy.deepcopy(job))
    second = score_job(copy.deepcopy(job))
    assert first == second
    assert json.loads(json.dumps(first, ensure_ascii=False)) == first


def test_failed_job_is_blocked_even_if_there_are_leftovers():
    job = _good_job()
    job["status"] = "failed"
    report = score_job(job)
    assert report["blocked"] is True
    assert report["verdict"] == "blocked"
    assert any(row["code"] == "JOB_NOT_SUCCEEDED" for row in report["blockers"])


def test_quiz_only_job_is_flagged_for_low_diversity_and_silent_degradation():
    job = _good_job()
    items = [_item(f"quiz-{index}", "supporting", "quiz", ["b6"]) for index in range(10)]
    resources = [_resource(item) for item in items]
    evidence = job["result"]["generation_evidence"]
    evidence["design_blueprint"]["items"] = items
    evidence["design_blueprint"]["capability_gaps"] = []
    evidence["execution_report"]["items"] = [
        {"item_id": item["item_id"], "status": "supporting_resource", "browser_ui_tested": False,
         "errors": [], "design_cases": [{"name": "默认", "status": "executed"}]}
        for item in items
    ]
    job["result"]["resources"] = resources
    report = score_job(job)
    diversity = next(row for row in report["dimensions"] if row["id"] == "diversity")
    traceability = next(row for row in report["dimensions"] if row["id"] == "traceability")
    gap_check = next(row for row in traceability["checks"] if row["id"] == "gap_honesty")
    assert diversity["score"] <= 10, diversity
    assert gap_check["score"] == 0, gap_check
    joined = "\n".join(report["recommendations"])
    assert "静默降级" in joined
    assert report["metrics"]["rich_count"] == 0


def test_declared_capability_gaps_remove_the_silent_degradation_penalty():
    job = _good_job()
    items = [_item("quiz-1", "supporting", "quiz", ["b6"])]
    job["result"]["generation_evidence"]["design_blueprint"]["items"] = items
    job["result"]["generation_evidence"]["design_blueprint"]["capability_gaps"] = [
        {"topic": "矩阵检查器", "requested_mechanism": "点击单元格看来源与公式代入",
         "reason": "当前模板库没有该能力", "source_block_ids": ["b6"]},
    ]
    job["result"]["resources"] = [_resource(items[0])]
    report = score_job(job)
    traceability = next(row for row in report["dimensions"] if row["id"] == "traceability")
    assert next(row for row in traceability["checks"] if row["id"] == "gap_honesty")["score"] == 2


def test_unknown_template_is_a_hard_blocker():
    job = _good_job()
    job["result"]["resources"][0]["template_id"] = "matrix-inspector-v1"
    report = score_job(job)
    assert report["blocked"] is True
    assert any(row["code"] == "UNKNOWN_TEMPLATE" for row in report["blockers"])


def test_resource_mismatch_is_a_hard_blocker():
    job = _good_job()
    job["result"]["resources"] = job["result"]["resources"][:2]  # 4 项任务书只剩 2 个资源
    report = score_job(job)
    assert report["blocked"] is True
    assert any(row["code"] == "RESOURCE_MISMATCH" for row in report["blockers"])


def test_quiz_without_questions_is_a_hard_blocker():
    job = _good_job()
    for resource in job["result"]["resources"]:
        if resource["template_id"] == "quiz":
            resource["questions"] = []
    report = score_job(job)
    assert any(row["code"] == "QUIZ_WITHOUT_QUESTIONS" for row in report["blockers"])


def test_duplicate_item_ids_are_a_hard_blocker():
    job = _good_job()
    job["result"]["generation_evidence"]["design_blueprint"]["items"][1]["item_id"] = "forecast-1"
    report = score_job(job)
    assert any(row["code"] == "DUPLICATE_ITEM_IDS" for row in report["blockers"])


def test_unknown_source_block_is_reported_but_does_not_crash():
    job = _good_job()
    job["result"]["generation_evidence"]["design_blueprint"]["items"][0]["source_block_ids"] = ["b_missing"]
    report = score_job(job)
    traceability = next(row for row in report["dimensions"] if row["id"] == "traceability")
    assert traceability["score"] < 15
    assert any("来源" in row for row in report["recommendations"])


def test_markdown_renders_all_sections():
    report = score_job(_good_job())
    markdown = render_markdown(report)
    assert "# 课件质量评分卡" in markdown
    assert "## 维度得分" in markdown
    assert "## 检查明细" in markdown
    assert "## 改进建议" in markdown
    assert "## 指标附录" in markdown
    assert "参考读数，不是发布门禁" in markdown


def test_enabled_template_constants_match_generation_registry():
    from app.lesson_pipeline import RICH_TEMPLATES as PIPELINE_RICH
    from app.lesson_pipeline import generation_registry

    assert set(ENABLED_TEMPLATES) == set(generation_registry())
    assert RICH_TEMPLATES == set(PIPELINE_RICH)


def test_review_closures_survive_multiple_rounds_and_can_be_reopened():
    from app.courseware_scorecard import _review_issue_stats
    issue = {'issue_id': 'math', 'severity': 'blocking'}
    first = {'issues': [issue], 'resolved_issues': []}
    second = {'issues': [], 'resolved_issues': [{'issue_id': 'math', 'evidence': '重新计算并逐项核对'}]}
    evidence = {'review_report': first, 'review_history': [{'stage': 'round1', 'report': second}],
                'final_review_report': {'issues': [], 'resolved_issues': []}}
    assert _review_issue_stats(evidence)[:3] == (1, 1, 1.0)
    evidence['final_review_report'] = first
    assert _review_issue_stats(evidence)[:3] == (1, 0, 0.0)
