# -*- coding: utf-8 -*-
"""案例库测试：只收通过门禁的片段、按模板/关键词检索、幂等、隐私截断。"""
import json
from copy import deepcopy
import pytest

from app.authoring_cases import index_job_cases, search_cases, planning_examples


def _job(passed=True, status="succeeded"):
    return {
        "owner_id": "teacher_a", "tenant_id": "tenant_a", "job_id": "job_1", "source_document_id": "src_1", "status": status,
        "quality_gate": {"passed": passed, "total": 86},
        "result": {"generation_evidence": {
            "dry_run": False, "delivery": {"content_review_passed": True},
            "final_review_report": {"verdict": "pass", "issues": []},
            "execution_report": {"passed": True, "items": [
                {"item_id": "r1", "status": "passed", "browser_ui_tested": False},
                {"item_id": "r2", "status": "supporting_resource"}]},
        }, "resources": [
            {"id": "r1", "blueprint_item_id": "r1", "template_id": "regression-lab-v1", "type": "experiment",
             "title": "回归实验", "description": "拖动数据点看斜率与残差。" * 40,
             "params": {"x": list(range(30)), "y": list(range(30))}},
            {"id": "r2", "blueprint_item_id": "r2", "template_id": "quiz", "type": "quiz", "title": "随堂测验",
             "description": "检验理解。", "params": {"questions": [{"question": "?"}]}},
        ]},
    }


def test_only_quality_passed_jobs_are_indexed(tmp_path):
    assert index_job_cases(tmp_path, _job(passed=False)) == 0
    assert index_job_cases(tmp_path, _job(status="failed")) == 0
    assert index_job_cases(tmp_path, _job()) == 2
    assert index_job_cases(tmp_path, _job()) == 0, "同一资源重复入库应幂等"


def test_search_by_template_and_query(tmp_path):
    index_job_cases(tmp_path, _job())
    all_cases = search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a")
    assert len(all_cases) == 2
    only_quiz = search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", template="quiz")
    assert [row["resource_id"] for row in only_quiz] == ["r2"]
    matched = search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", query="残差")
    assert [row["resource_id"] for row in matched] == ["r1"]


def test_persisted_teacher_edit_excludes_cases_even_if_revocation_write_failed(tmp_path):
    index_job_cases(tmp_path, _job())
    (tmp_path / "src_1.json").write_text(json.dumps({"resources": {"generation_evidence": {
        "teacher_changes": {"requires_review": True}}}}), encoding="utf-8")
    assert search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a") == []


def test_unreadable_learning_index_does_not_block_authoring(tmp_path):
    index_job_cases(tmp_path, _job())
    (tmp_path / "_cases/index.jsonl").write_bytes(bytes([255, 254, 255]))
    assert planning_examples(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", query="回归") == []


def test_case_record_truncates_long_text_and_params(tmp_path):
    index_job_cases(tmp_path, _job())
    row = next(row for row in search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a") if row["resource_id"] == "r1")
    assert len(row["description"]) <= 300
    assert len(row["params_summary"]) <= 1200
    assert "indexed_at" in row and row["job_id"] == "job_1"


@pytest.mark.parametrize("mutation", ["dry_run", "suggestions", "execution", "review", "owner", "unverified_resource"])
def test_unverified_results_never_enter_learning(tmp_path, mutation):
    job = _job()
    evidence = job["result"]["generation_evidence"]
    if mutation == "dry_run": evidence["dry_run"] = True
    elif mutation == "suggestions": evidence["final_review_report"]["issues"] = [{"severity": "warning"}]
    elif mutation == "execution": evidence["execution_report"]["passed"] = False
    elif mutation == "review": evidence["delivery"]["content_review_passed"] = False
    elif mutation == "owner": job.pop("owner_id")
    else: evidence["execution_report"]["items"] = []
    assert index_job_cases(tmp_path, job) == 0


def test_owner_scope_legacy_rows_and_bounded_chinese_retrieval(tmp_path):
    job = _job()
    index_job_cases(tmp_path, job)
    other = deepcopy(job)
    other["owner_id"] = "teacher_b"
    index_job_cases(tmp_path, other)
    assert search_cases(tmp_path) == []
    assert search_cases(tmp_path, owner_id="teacher_a", tenant_id="wrong") == []
    rows = search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", query="学习回归与残差分析")
    assert len(rows) == 1 and rows[0]["owner_id"] == "teacher_a"
    assert rows[0]["validation"]["browser_ui_tested"] is False
    assert rows[0]["validation"]["teacher_confirmed"] is False
    examples = planning_examples(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", query="回归", max_chars=3000)
    assert len(examples) == 1 and len(examples[0]["snapshot_sha256"]) == 64
    assert "owner_id" not in examples[0]
    assert planning_examples(tmp_path, owner_id="teacher_a", tenant_id="tenant_a", query="回归", max_chars=10) == []
    legacy = dict(rows[0]); legacy.pop("case_version"); legacy["case_id"] = "legacy"
    with (tmp_path / "_cases" / "index.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(legacy) + "\n")
    assert len(search_cases(tmp_path, owner_id="teacher_a", tenant_id="tenant_a")) == 2
