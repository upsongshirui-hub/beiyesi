"""Offline audit must detect loss without mutating a live generation store."""
import importlib.util
import json
from pathlib import Path
import pytest

from app.qmd import QmdBlock, QmdDocument

spec = importlib.util.spec_from_file_location("audit_qmd_acceptance", Path(__file__).parents[2] / "tools/audit_qmd_acceptance.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def document(content):
    return QmdDocument(source_document_version="fixture", blocks=[QmdBlock(
        block_id="fixture_block", block_type="paragraph", content=content,
        source_anchor=["fixture:p1"], source_hash="a" * 64)])


def test_audit_does_not_persist_interrupted_job_migration(tmp_path):
    path = tmp_path / "job_fixture.json"
    original = json.dumps({"job_id": "job_fixture", "status": "running", "progress": 30})
    path.write_text(original, encoding="utf-8")
    before = path.stat().st_mtime_ns
    audit.ReadOnlyQmdStore(tmp_path)
    assert path.read_text(encoding="utf-8") == original
    assert path.stat().st_mtime_ns == before
    assert list(tmp_path.iterdir()) == [path]


def test_audit_distinguishes_formatting_from_lost_text_without_copying_source():
    source = document("趋势影响预测，窗口为 3。")
    formatted = document("**趋势影响预测**，窗口为 3。")
    assert audit.compare_qmd(source, formatted)["content_retention_passed"]
    changed = audit.compare_qmd(source, document("窗口为 3。"))
    assert not changed["content_retention_passed"]
    assert changed["content_differences"][0]["block_id"] == "fixture_block"
    assert "趋势" not in json.dumps(changed, ensure_ascii=False)


def test_inventory_counts_aggregated_table_math_once_and_code_groups():
    math = {"mathml": "<math/>"}
    qmd = document({"rows": [[{"native_math": [math], "paragraphs": [{"native_math": [math]}]}]],
                    "language": "python", "code_role": "source", "code_group": "fixture:p1"})
    result = audit.inventory(qmd)
    assert result["native_math_objects"] == 1
    assert result["python_code_groups"] == 1


def test_usage_includes_rejected_and_repaired_responses_without_counting_metadata_or_cache():
    job = {"operation": "qmd_to_resources", "status": "succeeded", "usage": [
        {"chunk": 1, "reused_checkpoint": False, "repair_count": 1, "prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50,
         "attribution": {"items": {"msg_fixture": {"input_tokens": 30}}}},
        {"chunk": 2, "reused_checkpoint": True, "repair_count": 0, "total_tokens": 999},
        {"chunk": 3, "reused_checkpoint": False, "repair_count": 0, "total_tokens": 10}],
        "resource_validation_usage": [{"chunk": 1, "attempt": 0, "prompt_tokens": 15, "completion_tokens": 5, "total_tokens": 20}],
        "resource_repair_count": 1,
        "resource_validation_events": [{"status": "repair_requested"}, {"status": "repaired"}]}
    result = audit.stage_metadata(job)
    assert result["usage_totals"] == {"prompt_tokens": 45, "completion_tokens": 25, "total_tokens": 80}
    assert result["completed_response_usage_totals"]["total_tokens"] == 60
    assert result["rejected_response_usage_totals"]["total_tokens"] == 20
    assert result["recorded_model_responses"] == 3
    assert result["resource_validation_usage_records"] == 1
    assert result["reused_checkpoint_batches"] == 1
    assert result["validation_event_statuses"] == {"repair_requested": 1, "repaired": 1}


def test_failed_correction_usage_and_prior_failed_job_usage_are_included_in_aggregate():
    failed = audit.stage_metadata({"operation": "qmd_to_resources", "status": "failed", "usage": [],
        "resource_validation_usage": [{"chunk": 1, "attempt": 0, "total_tokens": 20},
                                      {"chunk": 1, "attempt": 1, "total_tokens": 30}]})
    resumed = audit.stage_metadata({"operation": "qmd_to_resources", "status": "succeeded", "usage": [
        {"chunk": 1, "reused_checkpoint": False, "repair_count": 0, "total_tokens": 40},
        {"chunk": 2, "reused_checkpoint": True}]})
    result = audit.aggregate_usage([failed, resumed])
    assert result["totals"] == {"total_tokens": 90}
    assert result["by_operation"] == {"qmd_to_resources": {"total_tokens": 90}}
    assert result["recorded_model_responses"] == 3
    assert result["responses_with_numeric_usage"] == 3
    assert result["rejected_response_usage_records"] == 2
    assert "not a provider billing total" in result["scope"]


def test_pipeline_usage_keeps_each_returned_attempt_and_excludes_cache_timing_and_diagnostics():
    result = audit.stage_metadata({"operation": "qmd_to_resources", "status": "succeeded",
        "pipeline_usage": [
            {"stage": "planning", "attempt": 0, "provider": "gpt-6-astra", "reused_checkpoint": False,
             "elapsed_seconds": 2.5, "prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40,
             "prompt_tokens_details": {"cached_tokens": 15}, "attribution": {"input_tokens": 999}},
            {"stage": "draft_1", "attempt": 0, "provider": "deepseek-v4-flash", "reused_checkpoint": False,
             "elapsed_seconds": 1, "total_tokens": 20},
            {"stage": "draft_1", "attempt": 1, "provider": "deepseek-v4-flash", "reused_checkpoint": False,
             "elapsed_seconds": 3, "total_tokens": 25},
            {"stage": "reviewing", "provider": "gpt-6-astra", "reused_checkpoint": True, "total_tokens": 999}],
        "pipeline_validation_events": [{"stage": "draft_1", "status": "repair_requested", "total_tokens": 20}]})
    assert result["usage_totals"] == {"prompt_tokens": 30, "completion_tokens": 10,
                                      "total_tokens": 85, "prompt_tokens_details.cached_tokens": 15}
    assert result["usage_records"] == 0
    assert result["pipeline_usage_records"] == 4
    assert result["pipeline_recorded_model_responses"] == result["recorded_model_responses"] == 3
    assert result["responses_with_numeric_usage"] == 3
    assert result["pipeline_reused_checkpoint_stages"] == 1
    assert result["pipeline_usage_by_stage"]["draft_1"] == {"total_tokens": 45}
    assert "reviewing" not in result["pipeline_usage_by_stage"]
    assert result["pipeline_usage_by_provider"]["deepseek-v4-flash"] == {"total_tokens": 45}
    assert result["pipeline_validation_event_statuses"] == {"repair_requested": 1}
    # Pipeline usage is not relabeled as accepted/rejected legacy responses;
    # the pipeline only records the attempt, so that distinction is unknown.
    assert result["completed_response_usage_totals"] == result["rejected_response_usage_totals"] == {}


def test_aggregate_includes_failed_pipeline_corrections_and_legacy_jobs_without_double_counting():
    legacy = audit.stage_metadata({"operation": "word_to_qmd", "usage": [{"total_tokens": 10}]})
    failed = audit.stage_metadata({"operation": "qmd_to_resources", "status": "failed", "pipeline_usage": [
        {"stage": "draft_1", "attempt": 0, "provider": "deepseek-v4-flash", "total_tokens": 20},
        {"stage": "draft_1", "attempt": 1, "provider": "deepseek-v4-flash", "total_tokens": 30}],
        "pipeline_validation_events": [{"status": "repair_requested"}, {"status": "rejected"}]})
    resumed = audit.stage_metadata({"operation": "qmd_to_resources", "status": "succeeded", "pipeline_usage": [
        {"stage": "planning", "provider": "gpt-6-astra", "reused_checkpoint": True},
        {"stage": "draft_1", "attempt": 0, "provider": "deepseek-v4-flash", "total_tokens": 40},
        {"stage": "reviewing", "attempt": 0, "provider": "gpt-6-astra", "total_tokens": 15}]})
    result = audit.aggregate_usage([legacy, failed, resumed])
    assert result["totals"] == {"total_tokens": 115}
    assert result["by_operation"] == {"word_to_qmd": {"total_tokens": 10}, "qmd_to_resources": {"total_tokens": 105}}
    assert result["recorded_model_responses"] == result["responses_with_numeric_usage"] == 5
    assert result["pipeline_recorded_model_responses"] == 4
    assert result["pipeline_reused_checkpoint_stages"] == 1
    assert result["pipeline_usage_by_stage"] == {"draft_1": {"total_tokens": 90}, "reviewing": {"total_tokens": 15}}
    assert result["pipeline_usage_by_provider"] == {"deepseek-v4-flash": {"total_tokens": 90}, "gpt-6-astra": {"total_tokens": 15}}
    assert result["rejected_response_usage_records"] == 0


def test_pipeline_response_without_usage_does_not_count_elapsed_time_as_numeric_usage():
    result = audit.stage_metadata({"pipeline_usage": [
        {"stage": "planning", "attempt": 0, "provider": "gpt-6-astra", "elapsed_seconds": 1.25},
        {"stage": "reviewing", "reused_checkpoint": True, "total_tokens": 100}]})
    assert result["recorded_model_responses"] == 1
    assert result["responses_with_numeric_usage"] == 0
    assert result["usage_totals"] == result["pipeline_response_usage_totals"] == {}
    assert result["pipeline_usage_by_provider"] == {"gpt-6-astra": {}}


def workflow_fixture(tmp_path):
    qmd = document("完整教材")
    payload = qmd.model_dump(mode="json")
    resources = {"resources": []}
    sample = {"source_document_id": "src_fixture", "teacher_revision_id": "rev_teacher", "restart_recovered": True}
    item = {"qmd": qmd, "resources": resources, "head_revision_id": "rev_teacher"}
    word = {"status": "succeeded", "dry_run": False, "provider": "gpt-6-astra",
            "result": {"qmd": payload, "head_revision_id": "rev_gpt"}}
    deepseek = {"status": "succeeded", "dry_run": False, "provider": "deepseek-v4-flash",
                "input_revision_id": "rev_gpt", "result": {"head_revision_id": "rev_resources"}}
    (tmp_path / "rev_gpt.json").write_text(json.dumps({"qmd": payload}), encoding="utf-8")
    teacher = {"revision_id": "rev_teacher", "qmd": payload, "resources": resources, "kind": "teacher_edit", "source_document_id": "src_fixture",
               "parent_revision_id": "rev_resources"}
    (tmp_path / "rev_teacher.json").write_text(json.dumps(teacher), encoding="utf-8")
    (tmp_path / "rev_resources.json").write_text(json.dumps({"revision_id": "rev_resources", "kind": "resources_generated",
                                                            "source_document_id": "src_fixture"}), encoding="utf-8")
    return sample, item, word, deepseek


def test_workflow_requires_both_real_stages_revision_link_and_persisted_teacher_edit(tmp_path):
    sample, item, word, deepseek = workflow_fixture(tmp_path)
    models = {"gpt": "gpt-6-astra", "deepseek": "deepseek-v4-flash"}
    evidence = audit.workflow_evidence(sample, item, word, deepseek, tmp_path, models)
    assert evidence["full_live_workflow_completed"]
    assert evidence["teacher_save_and_recovery_verified"]
    missing_deepseek = audit.workflow_evidence(sample, item, word, None, tmp_path, models)
    assert missing_deepseek["gpt_live_succeeded"]
    assert not missing_deepseek["deepseek_live_succeeded"]
    assert not missing_deepseek["full_live_workflow_completed"]
    wrong_model = audit.workflow_evidence(sample, item, word, {**deepseek, "provider": "other-model"}, tmp_path, models)
    assert not wrong_model["deepseek_live_succeeded"]
    wrong_revision = audit.workflow_evidence(sample, item, word, {**deepseek, "input_revision_id": "rev_other"}, tmp_path, models)
    assert wrong_revision["deepseek_live_succeeded"]
    assert not wrong_revision["live_chain_completed"]
    missing_restore = audit.workflow_evidence({**sample, "restart_recovered": False}, item, word, deepseek, tmp_path, models)
    assert missing_restore["live_chain_completed"]
    assert not missing_restore["full_live_workflow_completed"]


def test_teacher_head_id_alone_cannot_prove_saved_content_recovery(tmp_path):
    sample, item, word, deepseek = workflow_fixture(tmp_path)
    edited = document("存储内容与快照不一致")
    evidence = audit.workflow_evidence(sample, {**item, "qmd": edited}, word, deepseek, tmp_path, {})
    assert evidence["live_chain_completed"]
    assert not evidence["teacher_edit_persisted"]
    assert not evidence["teacher_save_and_recovery_verified"]


def test_multiple_teacher_resource_and_content_saves_preserve_generation_ancestry(tmp_path):
    sample, item, word, deepseek = workflow_fixture(tmp_path)
    prior = audit.read_json(tmp_path / "rev_teacher.json")
    prior["qmd"] = document("更早的教师正文与当前内容不同").model_dump(mode="json")
    prior["resources"] = {"resources": [{"id": "earlier"}]}
    (tmp_path / "rev_teacher.json").write_text(json.dumps(prior), encoding="utf-8")
    middle = {**prior, "revision_id": "rev_resourceedit", "kind": "teacher_resource_edit", "parent_revision_id": "rev_teacher"}
    head = {**prior, "revision_id": "rev_current", "parent_revision_id": "rev_resourceedit",
            "qmd": item["qmd"].model_dump(mode="json"), "resources": item["resources"]}
    for name, snapshot in (("rev_resourceedit", middle), ("rev_current", head)):
        (tmp_path / f"{name}.json").write_text(json.dumps(snapshot), encoding="utf-8")
    sample["teacher_revision_id"] = item["head_revision_id"] = "rev_current"
    result = audit.workflow_evidence(sample, item, word, deepseek, tmp_path, {})
    assert result["full_live_workflow_completed"]
    assert result["verified_teacher_edits_since_generation"] == 3
    head["kind"] = "teacher_resource_edit"
    (tmp_path / "rev_current.json").write_text(json.dumps(head), encoding="utf-8")
    assert audit.workflow_evidence(sample, item, word, deepseek, tmp_path, {})["full_live_workflow_completed"]


@pytest.mark.parametrize("damage", ["regeneration", "cycle", "cross_source", "missing", "mismatched_id", "corrupt"])
def test_invalid_teacher_ancestry_cannot_prove_recovery(tmp_path, damage):
    sample, item, word, deepseek = workflow_fixture(tmp_path)
    teacher = audit.read_json(tmp_path / "rev_teacher.json")
    teacher["parent_revision_id"] = "rev_middle"
    (tmp_path / "rev_teacher.json").write_text(json.dumps(teacher), encoding="utf-8")
    middle = {"revision_id": "rev_middle", "kind": "teacher_resource_edit", "source_document_id": "src_fixture",
              "parent_revision_id": "rev_resources"}
    if damage == "regeneration":
        middle["kind"] = "resources_generated"
    elif damage == "cycle":
        middle["parent_revision_id"] = "rev_teacher"
    elif damage == "cross_source":
        middle["source_document_id"] = "src_other"
    elif damage == "mismatched_id":
        middle["revision_id"] = "rev_other"
    if damage != "missing":
        (tmp_path / "rev_middle.json").write_text("{invalid" if damage == "corrupt" else json.dumps(middle), encoding="utf-8")
    result = audit.workflow_evidence(sample, item, word, deepseek, tmp_path, {})
    assert result["teacher_edit_persisted"]
    assert result["live_chain_completed"]
    assert not result["teacher_edit_follows_resource_generation"]
    assert not result["full_live_workflow_completed"]


def test_generation_endpoint_must_be_the_same_source_and_resources_kind(tmp_path):
    sample, item, word, deepseek = workflow_fixture(tmp_path)
    (tmp_path / "rev_resources.json").write_text(json.dumps({"revision_id": "rev_resources", "kind": "resources_generated",
                                                            "source_document_id": "src_other"}), encoding="utf-8")
    result = audit.workflow_evidence(sample, item, word, deepseek, tmp_path, {})
    assert not result["teacher_edit_follows_resource_generation"]


def test_resource_provenance_keeps_canonical_source_ai_and_platform_supplements_distinct():
    resources = [
        {"id": "canonical", "type": "interactive_content", "origin": "source", "source_block_id": "fixture_block"},
        {"id": "chart", "type": "interactive_content", "template_id": "chart-v1", "origin": "ai", "source_block_id": "fixture_block"},
        {"id": "template", "type": "quiz", "origin": "template", "source_block_id": "fixture_block", "data_origin": "teaching-simulation"},
        {"id": "teacher", "type": "quiz", "origin": "teacher", "source_block_id": "fixture_block"}]
    result = audit.resource_inventory(resources, document("教材"))
    assert result["canonical_source_records"] == 1
    assert result["canonical_source_records_by_origin"] == {"source": 1}
    assert result["ai_supplements"] == 1
    assert result["platform_template_supplements"] == 1
    assert result["teacher_supplements"] == 1
    assert result["teaching_simulation_supplements"] == 1
