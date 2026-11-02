"""Failed reviews remain editable candidates without becoming successful jobs."""
from copy import deepcopy
import json

import pytest
from fastapi.testclient import TestClient

from app import lesson_pipeline as pipeline
from app.main import create_app
from app.qmd import DeepSeekProvider, OpenAIProvider, QmdDocument
from test_qmd_api import PREFIX, confirm, generate, job_done, ok, uploaded, workflow


def prepare_candidate(workflow, monkeypatch, *, final_pass=False, correct_blueprint=False, preset_id=None, legacy=True):
    app, settings, factory = workflow
    client = factory()
    source_id, source = uploaded(client)
    confirm(client, source_id, source)
    assert generate(client, source_id, "word_to_qmd", dry_run=True)["status"] == "succeeded"
    before = ok(client.get(f"/source-documents/{source_id}"))
    plan = pipeline._local_blueprint(QmdDocument.model_validate(before["qmd"]))
    calls = []

    async def gpt(self, **kwargs):
        task = kwargs["task"]
        calls.append((task, json.loads(kwargs["user"])))
        if task in {"interaction_planning", "interaction_planning_supplement"}:
            return deepcopy(plan)
        issue = {"issue_id": "meaning_1", "item_id": plan["items"][0]["item_id"],
                 "severity": "blocking", "category": "pedagogy",
                 "source_block_ids": plan["items"][0]["source_block_ids"],
                 "problem": "验收预期未解释一步回测。", "requested_fix": "说明过去窗口和误差。"}
        if task.startswith("interaction_final_review") and final_pass:
            return {"verdict": "pass", "summary": "任务书和资源解释一致。", "issues": [],
                    "resolved_issues": [{"issue_id": "meaning_1", "evidence": "任务书已更正为仅使用过去观测，重新执行残差符合说明。"}]}
        return {"verdict": "revise", "summary": "仍需教师核对验收预期。", "issues": [issue], "resolved_issues": []}

    async def deepseek(self, **kwargs):
        task, payload = kwargs["task"], json.loads(kwargs["user"])
        calls.append((task, payload))
        assert task != "interaction_contract_repair", payload
        items = [payload["design_item"]] if "design_item" in payload else payload["blueprint"]["items"]
        resources = [{"id": item["item_id"], "blueprint_item_id": item["item_id"], "type": "experiment",
                      "title": item["title"], "source_block_id": item["source_block_ids"][0],
                      "template_id": item["template_id"], "template_version": "1",
                      "params": pipeline._default_params(item["template_id"]),
                      "data_origin": "teaching-simulation", "description": "教学模拟，非教材观测。",
                      "origin": "ai", "status": "candidate"} for item in items]
        result = {"resources": resources, "warnings": []}
        if task.startswith("interaction_revising"):
            resources[0]["description"] = "修订后的教学模拟；一步回测只用过去的观测。"
            if correct_blueprint:
                revised = deepcopy(payload["blueprint"])
                revised["items"][0]["test_cases"][0]["expected_behavior"] = "窗口为一时回测预测等于前一期观测，残差是观测减预测。"
                revised["items"][0]["feedback"] = "检查过去窗口均值和当前观测的差。"
                result["revised_blueprint"] = revised
        return result

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    settings.openai_api_key = settings.deepseek_api_key = "review-test-secret-never-return"
    if legacy and not final_pass:
        # Existing stored drafts came from the earlier fail-on-content-review policy.
        # Simulate that historical writer to keep compatibility and ownership coverage.
        original_pipeline = pipeline.run_lesson_pipeline
        async def historical_pipeline(**arguments):
            from app.lesson_review import save_review_draft
            from app.core import AppError
            bundle = await original_pipeline(**arguments)
            if bundle['generation_evidence']['final_review_report']['verdict'] == 'revise':
                save_review_draft(arguments['store'],arguments['job'],arguments['qmd'],bundle)
                raise AppError(422,'PIPELINE_REVIEW_FAILED','历史审核草稿',{'candidate_available':True})
            return bundle
        monkeypatch.setattr(pipeline,'run_lesson_pipeline',historical_pipeline)
    job = job_done(client, client.post("/generation-jobs", {"source_version_id": source_id, "operation": "qmd_to_resources",
                                                            **({"preset_id": preset_id} if preset_id else {})}))
    return client, source_id, before, job, calls


def test_failed_review_candidate_is_read_only_private_and_persistent(workflow, monkeypatch):
    app, settings, factory = workflow
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch, correct_blueprint=True)
    assert before["dry_run"] is True and before["providers"]["word_to_qmd"] == "local-deterministic"
    assert before["latest_generation_job"]["operation"] == "word_to_qmd"
    assert before["latest_generation_job"]["status"] == "succeeded"
    recorded_resource_model = settings.deepseek_model
    settings.deepseek_model = "changed-after-candidate-was-generated"
    settings.gpt_model = "changed-review-model-after-generation"
    assert job["status"] == "failed" and job["error_code"] == "PIPELINE_REVIEW_FAILED"
    assert job["candidate_available"] is True
    route = f"/generation-jobs/{job['job_id']}/review-draft"
    assert client.get(f"/generation-jobs/{job['job_id']}/result").status_code == 409
    with TestClient(app) as anonymous:
        assert anonymous.get(PREFIX + route).status_code == 401
    other = factory("teacher_b")
    assert other.get(f"/source-documents/{source_id}").status_code == 404
    assert other.get(route).status_code == 404
    assert other.post(route, {"expected_head_revision_id": before["revision_id"]}).status_code == 404
    draft = ok(client.get(route))
    assert draft["dry_run"] is False
    assert draft["providers"]["qmd_to_resources"] == recorded_resource_model
    assert draft["input_revision_id"] == before["revision_id"]
    assert draft["qmd"] == before["qmd"] and draft["blocks"] == before["blocks"]
    assert draft["summary"]["blocking_issue_count"] == 1
    assert draft["summary"]["execution_passed"] is True
    assert draft["generation_evidence"]["final_review_report"]["verdict"] == "revise"
    assert draft["generation_evidence"]["revision_report"]["blueprint_revised"] is True
    assert draft["generation_evidence"]["execution_report"]["items"][0]["design_cases"][0]["expected_behavior"].startswith("窗口为一")
    assert all(resource["needs_review"] and resource["status"] == "candidate" for resource in draft["resources"])
    assert "修订后的" in next(resource for resource in draft["resources"] if resource.get("blueprint_item_id"))["description"]
    assert "review-test-secret-never-return" not in json.dumps(draft)
    assert not {"owner_id", "tenant_id", "path", "settings"} & set(draft)
    after = ok(client.get(f"/source-documents/{source_id}"))
    latest = {"job_id": job["job_id"], "operation": "qmd_to_resources", "status": "failed"}
    assert after["latest_generation_job"] == latest
    assert after["head_revision_id"] == before["head_revision_id"] and after["resources"] == before["resources"]
    replacement = create_app(settings)
    try:
        reloaded = factory(target_app=replacement)
        rediscovered = ok(reloaded.get(f"/source-documents/{source_id}"))["latest_generation_job"]
        assert rediscovered == latest
        assert ok(reloaded.get(f"/generation-jobs/{rediscovered['job_id']}/review-draft")) == draft
        installed = ok(reloaded.post(route, {"expected_head_revision_id": draft["input_revision_id"]}))
        assert installed["revision_id"] != before["revision_id"]
        assert installed["status"] == "resources_review_draft"
        assert installed["generation_evidence"] == draft["generation_evidence"]
        assert installed["resources"] == draft["resources"]
        assert installed["dry_run"] is False
        assert installed["providers"] == {"word_to_qmd": "local-deterministic", "qmd_to_resources": recorded_resource_model}
        still_failed = ok(reloaded.get(f"/generation-jobs/{job['job_id']}"))
        assert still_failed["status"] == "failed" and still_failed["error_code"] == "PIPELINE_REVIEW_FAILED"
        store = replacement.state.qmd_store
        snapshot = json.loads((store.storage_dir / f"{installed['revision_id']}.json").read_text(encoding="utf-8"))
        assert snapshot["kind"] == "resources_review_draft" and snapshot["parent_revision_id"] == before["revision_id"]
        old = json.loads((store.storage_dir / f"{before['revision_id']}.json").read_text(encoding="utf-8"))
        assert old["resources"] is None
        assert reloaded.post(route, {"expected_head_revision_id": draft["input_revision_id"]}).status_code == 409
        assert ok(reloaded.get(f"/source-documents/{source_id}"))["revision_id"] == installed["revision_id"]
        from app.qmd import QmdStore
        persisted = QmdStore(store.storage_dir)
        assert persisted.get(source_id)["resources"]["generation_evidence"] == draft["generation_evidence"]
        assert persisted.get(source_id)["head_revision_id"] == installed["revision_id"]
        assert persisted.get(source_id)["dry_run"] is False
        assert persisted.get(source_id)["providers"] == installed["providers"]
    finally:
        replacement.state.engine.dispose()


@pytest.mark.parametrize("mismatched_field", ["owner_id", "tenant_id", "source_document_id"])
def test_latest_generation_job_ignores_unrelated_newer_records(workflow, monkeypatch, mismatched_field):
    app, settings, factory = workflow
    client, source_id, _, job, _ = prepare_candidate(workflow, monkeypatch)
    store = app.state.qmd_store
    foreign = {**store.job(job["job_id"]), "job_id": job["job_id"] + "_foreign",
               "created_at": "9999-01-01T00:00:00+00:00", mismatched_field: "unrelated",
               "result": {"private": "must not expose"}, "path": "private/provider/path"}
    with store._lock:
        store._jobs[foreign["job_id"]] = foreign
        store._write_json(store.storage_dir / f"{foreign['job_id']}.json", foreign)
    expected = {"job_id": job["job_id"], "operation": "qmd_to_resources", "status": "failed"}
    assert ok(client.get(f"/source-documents/{source_id}"))["latest_generation_job"] == expected
    replacement = create_app(settings)
    try:
        reloaded = factory(target_app=replacement)
        assert ok(reloaded.get(f"/source-documents/{source_id}"))["latest_generation_job"] == expected
    finally:
        replacement.state.engine.dispose()


def test_source_without_generation_has_no_latest_job(workflow):
    _, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    assert ok(client.get(f"/source-documents/{source_id}"))["latest_generation_job"] is None


def test_candidate_install_never_overwrites_teacher_revision(workflow, monkeypatch):
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch)
    route = f"/generation-jobs/{job['job_id']}/review-draft"
    assert client.post(route, {}).status_code == 422
    blocks = deepcopy(before["blocks"])
    blocks[0]["content"] = "教师在任务失败后修改的标题"
    saved = ok(client.post(f"/chapters/{before['chapter_id']}/revisions", {
        "blocks": blocks, "expected_head_revision_id": before["revision_id"]}))
    for expected in (before["revision_id"], saved["revision_id"]):
        response = client.post(route, {"expected_head_revision_id": expected})
        assert response.status_code == 409 and response.json()["code"] == "REVISION_CONFLICT"
    after = ok(client.get(f"/source-documents/{source_id}"))
    assert after["revision_id"] == saved["revision_id"] and after["blocks"][0]["content"] == blocks[0]["content"]
    assert ok(client.get(route))["blocks"] == before["blocks"]


def test_tampered_artifact_is_rejected_without_installing(workflow, monkeypatch):
    app, _, _ = workflow
    client, source_id, before, job, _ = prepare_candidate(workflow, monkeypatch)
    route = f"/generation-jobs/{job['job_id']}/review-draft"
    path = app.state.qmd_store.storage_dir / f"pipeline_{job['job_id']}_review_draft.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["bundle"]["generation_evidence"]["final_review_report"]["verdict"] = "pass"
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert client.get(route).status_code == 422
    assert client.post(route, {"expected_head_revision_id": before["revision_id"]}).status_code == 422
    assert ok(client.get(f"/source-documents/{source_id}"))["revision_id"] == before["revision_id"]


def test_revised_blueprint_drives_reexecution_review_and_embedded_design(workflow, monkeypatch):
    client, _, _, job, calls = prepare_candidate(workflow, monkeypatch, final_pass=True, correct_blueprint=True)
    assert job["status"] == "succeeded", job
    result = ok(client.get(f"/generation-jobs/{job['job_id']}/result"))
    evidence = result["generation_evidence"]
    assert evidence["revision_report"]["blueprint_revised"] is True
    assert evidence["initial_design_blueprint"] == next(payload for task, payload in calls if task == "interaction_revising")["blueprint"]
    revised = evidence["design_blueprint"]["items"][0]
    assert revised["test_cases"][0]["expected_behavior"].startswith("窗口为一")
    assert evidence["execution_report"]["items"][0]["design_cases"][0]["expected_behavior"] == revised["test_cases"][0]["expected_behavior"]
    assert next(resource for resource in result["resources"] if resource.get("blueprint_item_id"))["design"] == revised
    final_request = next(payload for task, payload in calls if task == "interaction_final_review")
    assert final_request["blueprint"] == evidence["design_blueprint"]
    assert job["candidate_available"] is False
    assert client.get(f"/generation-jobs/{job['job_id']}/review-draft").status_code == 404


@pytest.mark.parametrize("mutation", ["delete_item", "change_template", "change_source", "delete_gap", "delete_case"])
def test_revision_cannot_remove_scope_or_failed_acceptance(mutation):
    qmd = QmdDocument(source_document_version="fixture", chapter_title="时间序列", blocks=[
        {"block_id": "paragraph_1", "block_type": "paragraph", "content": "时间序列预测", "source_anchor": ["fixture:1"]}])
    original = pipeline._local_blueprint(qmd)
    original["capability_gaps"] = [{"source_block_ids": ["paragraph_1"], "topic": "时间序列",
                                    "requested_mechanism": "复杂模型", "reason": "当前模板未支持"}]
    revised = deepcopy(original)
    if mutation == "delete_item":
        revised["items"] = []
    elif mutation == "change_template":
        revised["items"][0]["template_id"] = "regression-lab-v1"
    elif mutation == "change_source":
        revised["items"][0]["source_block_ids"] = ["invented"]
    elif mutation == "delete_gap":
        revised["capability_gaps"] = []
    else:
        revised["items"][0]["test_cases"] = []
    assert pipeline.validate_revision({"revised_blueprint": revised, "resources": [], "warnings": []}, qmd, original)


def test_final_revise_cannot_silently_drop_previous_issue():
    qmd = QmdDocument(source_document_version="fixture", chapter_title="时间序列", blocks=[
        {"block_id": "paragraph_1", "block_type": "paragraph", "content": "时间序列预测", "source_anchor": ["fixture:1"]}])
    plan = pipeline._local_blueprint(qmd)
    issue = {"issue_id": "first", "item_id": plan["items"][0]["item_id"], "severity": "blocking",
             "category": "pedagogy", "source_block_ids": ["paragraph_1"], "problem": "错误", "requested_fix": "纠正"}
    previous = {"verdict": "revise", "summary": "待修改", "issues": [issue], "resolved_issues": []}
    final = deepcopy(previous)
    final["issues"][0]["issue_id"] = "different"
    assert "final review must retain or explicitly resolve every previous issue" in pipeline.validate_review(final, qmd, plan, previous)

def test_assistant_can_refine_failed_draft_without_installing_it_first(workflow,monkeypatch):
    client, source_id, before, old_job, calls=prepare_candidate(workflow,monkeypatch)
    request={'source_version_id':source_id,'operation':'qmd_to_resources','refine_existing':True,
        'review_job_id':old_job['job_id'],'expected_head_revision_id':before['revision_id'],
        'refinement_request':'按已给建议继续优化'}
    assert client.post('/generation-jobs',{**request,'expected_head_revision_id':'stale'}).status_code==409
    other=workflow[2]('teacher_b')
    assert other.post('/generation-jobs',request).status_code==404
    calls.clear()
    job=job_done(client,client.post('/generation-jobs',request))
    assert 'refinement_seed' not in job
    assert job['refinement'] is True
    assert job['candidate_available'] is True
    assert not any('planning' in task or 'draft_' in task for task,_ in calls)
    assert any(task=='interaction_revising' for task,_ in calls)
    assert ok(client.get(f'/source-documents/{source_id}'))['revision_id']==before['revision_id']
    assert ok(client.get(f"/generation-jobs/{old_job['job_id']}"))['status']=='failed'


def test_new_content_review_suggestions_save_course_without_teacher_install(workflow,monkeypatch):
    client,source_id,before,job,calls=prepare_candidate(workflow,monkeypatch,legacy=False)
    assert job['status']=='succeeded'
    result=ok(client.get(f"/generation-jobs/{job['job_id']}/result"))
    assert result['generation_evidence']['final_review_report']['verdict']=='revise'
    assert result['generation_evidence']['delivery']['content_review_passed'] is False
    saved=ok(client.get(f'/source-documents/{source_id}'))
    assert saved['revision_id']!=before['revision_id']
    assert saved['resources']==result['resources']
    assert sum(task.startswith('interaction_revising') for task,_ in calls)==2
