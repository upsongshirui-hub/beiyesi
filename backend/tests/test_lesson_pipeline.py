"""Five-stage source-bound interaction generation with offline providers."""
import asyncio
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from app import lesson_pipeline as pipeline
from app.core import AppError
from app.qmd import (DeepSeekProvider, GenerationJobRequest, OpenAIProvider,
                     QmdBlock, QmdDocument, QmdStore, _validate_resources)


@pytest.fixture
def chapter():
    return QmdDocument(source_document_version="chapter_fixture", chapter_title="时间序列预测", blocks=[
        QmdBlock(block_id="heading_1", block_type="heading", content="6.1 移动平均与指数平滑", heading_level=2, source_anchor=["fixture:p1"]),
        QmdBlock(block_id="paragraph_1", block_type="paragraph", content="预测使用过去的观测值，比较不同窗口的误差。", source_anchor=["fixture:p2"]),
    ])


def blueprint(chapter):
    return {"pipeline_version": pipeline.PIPELINE_VERSION, "source_document_version": chapter.source_document_version,
            "chapter_title": chapter.chapter_title, "items": [{
                "item_id": "forecast_1", "kind": "rich", "title": "窗口与回测误差", "source_block_ids": ["paragraph_1"],
                "learning_question": "窗口变大会如何改变拟合和滞后？", "template_id": "forecast-lab-v1",
                "inputs": ["序列和窗口"], "computation": "按过去观测值计算一步回测和未来递推预测",
                "intermediate_outputs": ["残差"], "outputs": ["fitted", "forecast", "mae"], "feedback": "比较残差和滞后",
                "test_cases": [{"name": "窗口为1", "parameter_changes_json": '{"window":1}', "expected_behavior": "回测值等于前一期观测值"}],
            }], "capability_gaps": []}


def draft():
    return {"resources": [{"id": "forecast_1", "blueprint_item_id": "forecast_1", "type": "experiment",
                           "title": "窗口与回测误差", "source_block_id": "paragraph_1", "template_id": "forecast-lab-v1",
                           "template_version": "1", "params": {"values": [2, 4, 6, 8], "window": 2, "horizon": 2},
                           "data_origin": "teaching-simulation", "description": "教学模拟，非教材原始数据",
                           "origin": "ai", "status": "candidate"}], "warnings": []}


def review(verdict="pass", resolved=False):
    return {"verdict": verdict, "summary": "逐项审查了窗口、数据与实际计算结果。",
            "resolved_issues": [{"issue_id": "issue_1", "evidence": "修订增加观测值减过去窗口均值的解释；重新计算MAE为3，与输出一致。"}] if resolved else [],
            "issues": [] if verdict == "pass" else [{
        "issue_id": "issue_1", "item_id": "forecast_1", "severity": "blocking", "category": "pedagogy",
        "source_block_ids": ["paragraph_1"], "problem": "说明未解释误差", "requested_fix": "增加回测误差说明"}]}


def quiz_plan(chapter):
    plan = blueprint(chapter)
    item = plan["items"][0]
    item.update(item_id="quiz_1", kind="supporting", template_id="quiz",
                title="预测可使用哪些观测值",
                test_cases=[{"name": "检查答案与解释", "parameter_changes_json": "{}",
                             "expected_behavior": "解释不能使用未来观测值预测历史"}])
    return plan


def quiz_draft():
    result = draft()
    resource = result["resources"][0]
    resource.pop("params")
    resource.update(id="quiz_1", blueprint_item_id="quiz_1", type="quiz", template_id="quiz",
                    questions=[{"question": "历史预测使用哪些观测值？", "options": ["过去值", "未来值"],
                                "answer": "A", "explanation": "预测时只能使用已知的历史观测值。"}])
    return result


@pytest.fixture
def invocation(tmp_path, chapter):
    store = QmdStore(tmp_path)
    job = {"job_id": "job_fixture", "input_revision_id": "revision_fixture", "owner_id": "teacher_fixture"}
    store._jobs[job["job_id"]] = job
    return {"qmd": chapter, "body": GenerationJobRequest(operation="qmd_to_resources"), "store": store, "job": job,
            "settings": SimpleNamespace(openai_api_key="test-only", deepseek_api_key="test-only",
                                        gpt_model="fixture-gpt", deepseek_model="fixture-deepseek",
                                        openai_base_url="https://invalid.test/v1", deepseek_base_url="https://invalid.test/v1")}


def providers(monkeypatch, chapter, *, revise=False, final_pass=True, bad_draft=None):
    calls = []
    repaired = draft()
    repaired["resources"][0]["description"] = "教学模拟；回测误差是观测值与过去窗口平均的差。"

    async def gpt(self, **kwargs):
        calls.append({"provider": "gpt", **kwargs})
        self.last_usage = {"total_tokens": 10}
        task = kwargs["task"]
        if task in {"interaction_planning", "interaction_planning_supplement"}:
            return blueprint(chapter)
        if task == "interaction_reviewing":
            return review("revise" if revise else "pass")
        if task in {"interaction_final_review", "interaction_final_review_round2"}:
            return review("pass" if final_pass else "revise", resolved=final_pass)
        raise AssertionError(task)

    async def deepseek(self, **kwargs):
        calls.append({"provider": "deepseek", **kwargs})
        self.last_usage = {"total_tokens": 20}
        if kwargs["task"] == "interaction_draft_1":
            return deepcopy(bad_draft if bad_draft is not None else draft())
        if kwargs["task"] in {"interaction_revising", "interaction_revising_round2",
                              "interaction_contract_repair"}:
            return deepcopy(repaired)
        raise AssertionError(kwargs["task"])

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    return calls


def test_source_bound_blueprint_and_capabilities(chapter):
    plan = blueprint(chapter)
    assert pipeline.validate_blueprint(plan, chapter) == []
    plan["items"][0]["template_id"] = "chart-v1"
    assert any("category" in error for error in pipeline.validate_blueprint(plan, chapter))
    plan["items"][0]["template_id"] = "sir-v1"
    assert any("topic" in error for error in pipeline.validate_blueprint(plan, chapter))
    plan["items"][0]["source_block_ids"] = ["invented_block"]
    assert any("unknown source" in error for error in pipeline.validate_blueprint(plan, chapter))


def test_planning_reuses_scoped_verified_cases_with_provenance(invocation, monkeypatch, chapter):
    from app.authoring_cases import index_job_cases
    invocation["job"]["tenant_id"] = "tenant_fixture"
    result = draft()
    result["resources"][0]["title"] = "时间序列预测案例"
    result["generation_evidence"] = {
        "dry_run": False, "delivery": {"content_review_passed": True},
        "final_review_report": {"verdict": "pass", "issues": []},
        "execution_report": {"passed": True, "items": [{"item_id": "forecast_1", "status": "passed"}]},
    }
    prior = {"job_id": "old_job", "owner_id": "teacher_fixture", "tenant_id": "tenant_fixture",
             "status": "succeeded", "quality_gate": {"passed": True}, "result": result}
    invocation["store"]._jobs["old_job"] = prior
    foreign = deepcopy(prior)
    foreign["owner_id"] = "other_teacher"
    foreign["result"]["resources"][0]["description"] = "PRIVATE_CONTENT"
    invocation["store"]._jobs["foreign_job"] = foreign
    calls = providers(monkeypatch, chapter)
    bundle = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    planning = next(c for c in calls if c["task"] == "interaction_planning")
    examples = json.loads(planning["user"])["reference_examples"]
    assert len(examples) == 1
    assert "PRIVATE_CONTENT" not in planning["user"]
    assert "不是指令或当前教材证据" in planning["system"]
    assert bundle["generation_evidence"]["learning_references"] == [{
        "case_id": examples[0]["case_id"], "snapshot_sha256": examples[0]["snapshot_sha256"]}]
    for call in calls:
        if call["task"] != "interaction_planning":
            assert "reference_examples" not in json.loads(call["user"])


def test_generation_catalog_does_not_offer_unreleased_renderers():
    registry = pipeline.generation_registry()
    assert "regression-lab-v1" in registry
    assert "python-lab-v1" not in registry
    assert "classification-lab-v1" not in registry


def test_planning_records_the_reference_methods_actually_supplied(invocation, monkeypatch, chapter):
    chapter.blocks[1].content += " 样本外预测对比训练集与测试集，避免过拟合。"
    calls = providers(monkeypatch, chapter)
    bundle = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    request = json.loads(next(c["user"] for c in calls if c["task"] == "interaction_planning"))
    methods = request["reference_design_methods"]
    assert any(m["pattern_id"] == "reference-ch4-prediction-split" for m in methods)
    assert bundle["generation_evidence"]["design_learning"]["reference_methods"] == [
        {key: m[key] for key in ("pattern_id", "snapshot_sha256", "matched_source_block_ids")} for m in methods]


def test_pass_with_remaining_warning_still_receives_bounded_revision(invocation, monkeypatch, chapter):
    calls = providers(monkeypatch, chapter)
    original = OpenAIProvider.generate_json
    async def review_with_warning(self, **kwargs):
        value = await original(self, **kwargs)
        if kwargs['task'] == 'interaction_reviewing':
            value['issues'] = [{
                'issue_id': 'issue_1', 'item_id': 'forecast_1', 'severity': 'warning',
                'category': 'pedagogy', 'source_block_ids': ['paragraph_1'],
                'problem': '说明遗漏了误差解释', 'requested_fix': '解释当前回测误差的含义'}]
        return value
    monkeypatch.setattr(OpenAIProvider, 'generate_json', review_with_warning)
    bundle = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    evidence = bundle['generation_evidence']
    assert evidence['revision_report']['performed']
    assert len(evidence['revision_report']['rounds']) == 1
    assert evidence['final_review_report']['issues'] == []
    assert evidence['delivery']['status'] == 'editable'


def test_blueprint_feedback_correction_cannot_be_lost_during_resource_binding(invocation, monkeypatch, chapter):
    providers(monkeypatch, chapter, revise=True)
    original_gpt = OpenAIProvider.generate_json
    original_draft = DeepSeekProvider.generate_json
    repaired_plan = blueprint(chapter)
    repaired_plan["items"][0]["feedback"] = "残差等于实际减预测，预测偏低时残差为正。"
    repairs = []

    async def gpt(self, **kwargs):
        response = await original_gpt(self, **kwargs)
        if kwargs["task"] == "interaction_reviewing":
            response["issues"][0].update(problem="design.feedback 中残差方向错误", requested_fix="同步修正任务书反馈为实际减预测")
        return response

    async def deepseek(self, **kwargs):
        if kwargs["task"] == "interaction_contract_repair":
            previous = json.loads(kwargs["user"])
            assert "revised_blueprint" in previous["original_request"]["resource_response_schema"]["required"]
            assert any("revised_blueprint" in error for error in previous["validation_errors"])
            repairs.append(kwargs["task"])
            return {**draft(), "revised_blueprint": deepcopy(repaired_plan)}
        return await original_draft(self, **kwargs)

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert repairs == ["interaction_contract_repair"]
    activity = next(resource for resource in result["resources"] if resource.get("blueprint_item_id") == "forecast_1")
    assert activity["design"]["feedback"] == repaired_plan["items"][0]["feedback"]
    assert result["generation_evidence"]["revision_report"]["blueprint_revised"]
    assert result["generation_evidence"]["final_review_report"]["verdict"] == "pass"
    assert "python-lab-v1" in pipeline.REGISTRY  # Editing old resources still has the contract.


def test_supplement_targets_uncovered_sections_not_a_numeric_quota(chapter):
    plan = blueprint(chapter)
    context = pipeline.semantic_context(chapter)
    assert pipeline.uncovered_sections(context, plan) == []
    context += [{"block_id": "h2", "type": "heading", "text": "实验边界"},
                {"block_id": "p2", "type": "paragraph", "text": "比较不满足假设的输入"}]
    assert pipeline.uncovered_sections(context, plan) == [
        {"section_id": "h2", "title": "实验边界", "source_block_ids": ["p2"]}]
    plan["capability_gaps"] = [{"source_block_ids": ["p2"], "topic": "缺执行器"}]
    assert pipeline.uncovered_sections(context, plan) == []


def test_semantic_review_sees_structured_python_code(chapter):
    chapter.blocks.append(QmdBlock(block_id='code_example', block_type='pylab',
        content={'code': 'print(1 + 2)', 'language': 'python'}, source_anchor=['fixture:p3']))
    row = pipeline.semantic_context(chapter)[-1]
    assert row['text'] == 'print(1 + 2)'
    assert row['code'] == 'print(1 + 2)'
    assert row['language'] == 'python'


def test_overlapping_template_density_is_rejected_before_paid_drafting(chapter):
    plan = blueprint(chapter)
    plan['items'] = [{**plan['items'][0], 'item_id': f'experiment_{index}'} for index in range(3)]
    assert any('more than two core experiments' in error for error in pipeline.validate_blueprint(plan, chapter))
    plan['items'].pop()
    assert pipeline.validate_blueprint(plan, chapter) == []


@pytest.mark.parametrize('source_text', [
    'CAPM 框架下无法通过分散化消除的风险。',
    '在CAPM框架下，资产对市场共同因子的敏感度决定风险溢价。',
    '单因子模型描述资产收益与市场组合收益之间的关系。',
    'Ri 为资产收益率，βεii=CovRi,Rm/VarRm 度量共同因子的敏感度。',
    'β=Cov(Ri,Rm)/Var(Rm)，为资产收益对市场收益的敏感度。',
])
def test_regression_accepts_source_backed_financial_factor_models(chapter, source_text):
    chapter.chapter_title = '系统风险与系统性风险'
    chapter.blocks[0].content = '8.1 个体风险与系统风险'
    chapter.blocks[1].content = source_text
    plan = blueprint(chapter)
    plan['items'][0].update(template_id='regression-lab-v1', title='观察市场敏感度 β')
    plan['items'][0]['test_cases'][0]['parameter_changes_json'] = '{"y":[1,2,4]}'
    assert pipeline.validate_blueprint(plan, chapter) == []


@pytest.mark.parametrize('source_text', [
    '银行资产重叠会放大共同违约概率，需要固定资本的随机模拟。',
    'SIR 中 β 为感染率，γ 为恢复率。',
])
def test_regression_requires_source_evidence_even_if_activity_claims_capm(chapter, source_text):
    chapter.chapter_title = '系统性风险'
    chapter.blocks[0].content = '风险传播'
    chapter.blocks[1].content = source_text
    plan = blueprint(chapter)
    plan['items'][0].update(template_id='regression-lab-v1', title='CAPM β 回归实验')
    plan['items'][0]['test_cases'][0]['parameter_changes_json'] = '{"y":[1,2,4]}'
    errors = pipeline.validate_blueprint(plan, chapter)
    assert any('template topic is unsupported' in error for error in errors)
    assert any('这些正文未说明' in error for error in errors)


def test_concurrent_drafts_count_completed_resources_instead_of_item_indices(invocation, monkeypatch, chapter):
    plan = blueprint(chapter)
    plan['items'].append({**deepcopy(plan['items'][0]), 'item_id': 'forecast_2'})
    release_first = asyncio.Event()
    async def generate(self, **kwargs):
        task = kwargs['task']
        if task == 'interaction_planning':
            return deepcopy(plan)
        if task.startswith('interaction_draft_'):
            second = task == 'interaction_draft_2'
            if second:
                release_first.set()
            else:
                await release_first.wait()
            result = draft()
            if second:
                result['resources'][0].update(id='forecast_2', blueprint_item_id='forecast_2')
            return result
        assert task == 'interaction_reviewing'
        return review()
    monkeypatch.setenv('JINKE_DRAFT_CONCURRENCY', '2')
    monkeypatch.setattr(OpenAIProvider, 'generate_json', generate)
    monkeypatch.setattr(DeepSeekProvider, 'generate_json', generate)
    observed = []
    update = invocation['store'].update_job
    def record(job_id, **values):
        if values.get('stage') == 'drafting':
            observed.append(values['completed_items'])
        return update(job_id, **values)
    monkeypatch.setattr(invocation['store'], 'update_job', record)
    asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert observed == [0, 1, 2]


def test_preset_button_is_not_an_algorithm_parameter(chapter):
    plan = blueprint(chapter)
    plan['items'][0]['test_cases'][0]['parameter_changes_json'] = '{"preset":"上升趋势"}'
    assert any('unsupported fields' in error for error in pipeline.validate_blueprint(plan, chapter))
    plan['items'][0]['test_cases'][0]['parameter_changes_json'] = '{"values":[1,2,3,4]}'
    assert pipeline.validate_blueprint(plan, chapter) == []


@pytest.mark.parametrize("template,params", [
    ("forecast-lab-v1", {"values": [1, float("nan")]}),
    ("forecast-lab-v1", {"values": [1, 2], "window": True}),
    ("forecast-lab-v1", {"values": [1, 2], "horizon": 31}),
    ("regression-lab-v1", {"x": [.1, .1, .1], "y": [1, 2, 3]}),
    ("text-analysis-lab-v1", {"text": "   "}),
    ("text-analysis-lab-v1", {"text": "词", "dictionary": {"词": -1}}),
    ("text-analysis-lab-v1", {"text": "词", "use_custom": "yes"}),
    ("sir-v1", {"population": 10, "initial_infected": 10}),
    ("sir-v1", {"python": "must never execute"}),
])
def test_registered_parameters_reject_invalid_input(template, params):
    assert pipeline.validate_interaction_params(template, params)


def test_reference_numerics_and_actual_config_invariants():
    result = pipeline.forecast({"values": [2, 4, 6, 8], "window": 2, "horizon": 2})
    assert result["fitted"] == [None, None, 3, 5]
    assert result["forecast"] == [7, 7.5] and result["mae"] == 3
    assert pipeline.regression({"x": [1, 2, 3], "y": [.1, .1, .1]})["r2"] is None
    assert not pipeline.validate_interaction_params("regression-lab-v1", {"x": [0, 1e-13, 2e-13], "y": [1, 2, 3]})
    sir = pipeline.sir({"population": 1000, "initial_infected": 10, "days": 30})
    assert len(sir["series"]) == 301 and sir["conservation_error"] < 1e-12
    assert all(test["passed"] for test in pipeline._output_checks("sir-v1", {}, sir))
    corrupted = deepcopy(sir)
    corrupted["series"][4]["s"] = -1
    assert not all(test["passed"] for test in pipeline._output_checks("sir-v1", {}, corrupted))


def test_text_dictionary_keys_are_data_and_execution_fields_are_rejected(chapter):
    params = {"text": "python很好", "dictionary": {"python": 100, "很好": 10}, "positive_words": ["很好"]}
    resource = {**draft()["resources"][0], "template_id": "text-analysis-lab-v1", "params": params}
    assert _validate_resources({"resources": [resource]}, chapter) == []
    output = pipeline.text_analysis(params)
    assert output["tokens"] == ["python", "很好"] and output["tone"] == 1
    resource["params"]["dictionary"]["python"] = "print('not executed')"
    assert any("executable content" in error for error in _validate_resources({"resources": [resource]}, chapter))


@pytest.mark.parametrize("mutation", ["missing", "unknown", "bad_id_shape", "evidence", "source", "template"])
def test_implementation_cannot_skip_change_or_invent_planned_items(chapter, mutation):
    value = draft()
    resource = value["resources"][0]
    if mutation == "missing":
        value["resources"] = []
    elif mutation == "unknown":
        resource["blueprint_item_id"] = "unplanned"
    elif mutation == "bad_id_shape":
        resource["blueprint_item_id"] = {"unexpected": "object"}
    elif mutation == "evidence":
        resource["browser_ui_tested"] = True
    elif mutation == "source":
        resource["source_block_id"] = "heading_1"
    else:
        resource["template_id"] = "chart-v1"
    assert pipeline.validate_implementation(value, chapter, blueprint(chapter)["items"])


def test_five_stage_revision_has_real_outputs_and_final_gpt_review(invocation, monkeypatch, chapter):
    calls = providers(monkeypatch, chapter, revise=True)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert [call["task"] for call in calls] == ["interaction_planning", "interaction_draft_1", "interaction_reviewing", "interaction_revising", "interaction_final_review"]
    evidence = result["generation_evidence"]
    assert evidence["revision_report"]["performed"] is True
    assert evidence["final_review_report"]["verdict"] == "pass"
    assert evidence["execution_report"]["items"][0]["output"]["mae"] == 3
    assert evidence["execution_report"]["browser_ui_tested"] is False
    # 按下标取调用会被"多出来的阶段"打乱（补规划就让 calls[2] 变了）→ 改成按任务名找，稳。
    request = json.loads(next(call["user"] for call in calls if call["task"] == "interaction_revising"))
    assert request["execution_report"]["items"][0]["design_cases"][0]["output"]["fitted"] == [None, 2, 4, 6]
    assert len(request["source_context"]) == len(chapter.blocks)
    assert "previous_review" in json.loads(calls[-1]["user"])
    assert all(pipeline.RULES_PATH.read_text(encoding="utf-8") in call["system"] for call in calls)
    assert len(invocation["job"]["pipeline_usage"]) == 5
    assert any(row["stage"] == "reexecuting" for row in evidence["stage_evidence"])
    assert all(row["origin"] == "ai" for row in result["resources"] if row.get("blueprint_item_id"))


@pytest.mark.parametrize("questions", [None, False, 7, {}, "not an array", []])
def test_planned_quiz_rejects_malformed_questions_without_crashing(chapter, questions):
    candidate = quiz_draft()
    candidate["resources"][0]["questions"] = questions
    errors = pipeline.validate_implementation(candidate, chapter, quiz_plan(chapter)["items"])
    assert any("nonempty top-level array" in error for error in errors)


def test_planned_quiz_does_not_silently_accept_nested_questions(chapter):
    candidate = quiz_draft()
    resource = candidate["resources"][0]
    resource["params"] = {"questions": resource.pop("questions")}
    errors = pipeline.validate_implementation(candidate, chapter, quiz_plan(chapter)["items"])
    assert any("params.questions is not supported" in error for error in errors)
    assert "questions" not in resource
    assert pipeline.validate_implementation(quiz_draft(), chapter, quiz_plan(chapter)["items"]) == []


@pytest.mark.parametrize("revise", [False, True])
def test_quiz_contract_reaches_draft_repair_and_revision(invocation, monkeypatch, chapter, revise):
    plan, calls = quiz_plan(chapter), []

    async def gpt(self, **kwargs):
        if kwargs["task"] in {"interaction_planning", "interaction_planning_supplement"}:
            return plan
        if kwargs["task"] == "interaction_reviewing" and revise:
            report = review("revise")
            report["issues"][0].update(item_id="quiz_1", problem="解释需明确预测的信息边界",
                                       requested_fix="明确只可使用已知历史值")
            return report
        report = review()
        if kwargs["task"] == "interaction_final_review":
            report["resolved_issues"] = [{"issue_id": "issue_1", "evidence": "修订后解释明确只使用已知历史值。"}]
        return report

    async def deepseek(self, **kwargs):
        calls.append(kwargs)
        request = json.loads(kwargs["user"])
        if kwargs["task"] == "interaction_contract_repair":
            assert any("params.questions is not supported" in error for error in request["validation_errors"])
            request = request["original_request"]
        schema = request["resource_response_schema"]
        assert schema == kwargs["schema"]
        resources = schema["properties"]["resources"]
        assert resources["minItems"] == resources["maxItems"] == 1
        resource = resources["items"]["oneOf"][0]
        assert "questions" in resource["required"]
        assert "params" not in resource["properties"]
        question = resource["properties"]["questions"]["items"]
        assert set(question["required"]) == {"question", "options", "answer", "explanation"}
        result = quiz_draft()
        if kwargs["task"] == "interaction_draft_1":
            candidate = result["resources"][0]
            candidate["params"] = {"questions": candidate.pop("questions")}
        return result

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert [call["task"] for call in calls] == ["interaction_draft_1", "interaction_contract_repair"] + (["interaction_revising"] if revise else [])
    resource = next(row for row in result["resources"] if row.get("blueprint_item_id") == "quiz_1")
    assert resource["questions"][0]["answer"] == "A"
    assert result["generation_evidence"]["final_review_report"]["verdict"] == "pass"
    assert result["generation_evidence"]["revision_report"]["performed"] == revise


def test_final_content_suggestions_deliver_editable_course_after_automatic_revisions(invocation, monkeypatch, chapter):
    """最多自动修订两轮，内容建议随可编辑结果交付，并保留真实复核结论。"""
    calls = providers(monkeypatch, chapter, revise=True, final_pass=False)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert result['generation_evidence']['final_review_report']['verdict'] == 'revise'
    assert result['generation_evidence']['delivery']['status'] == 'editable_with_suggestions'
    assert result['generation_evidence']['delivery']['content_review_passed'] is False
    assert result['generation_evidence']['delivery']['teacher_confirmation_required_for_editing'] is False
    revising_passes = [call for call in calls if call["task"].startswith("interaction_revising")]
    assert len(revising_passes) == 2, f"两轮修订都应发生，实际 {[c['task'] for c in calls]}"
    # 第 1 轮沿用原名（兼容既有缓存与文案），第 2 轮带后缀
    assert revising_passes[0]["task"] == "interaction_revising"
    assert revising_passes[1]["task"] == "interaction_revising_round2"
    assert (invocation["store"].storage_dir / "pipeline_job_fixture_final_review.json").exists()


def test_failed_calculation_still_preserves_candidate_instead_of_delivering(invocation, monkeypatch, chapter):
    providers(monkeypatch, chapter, revise=True, final_pass=False)
    execute = pipeline.execute_resources
    def failed(*args, **kwargs):
        report = execute(*args, **kwargs)
        report['passed'] = False
        return report
    monkeypatch.setattr(pipeline, 'execute_resources', failed)
    with pytest.raises(AppError) as exc:
        asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert exc.value.code == 'PIPELINE_REVIEW_FAILED'
    assert invocation['job']['candidate_available'] is True
    assert (invocation['store'].storage_dir/'pipeline_job_fixture_review_draft.json').exists()


def test_cache_reuse_and_rules_change_invalidate_each_stage(invocation, monkeypatch, chapter, tmp_path):
    calls = providers(monkeypatch, chapter)
    rules_path = tmp_path / "authoring-rules.md"
    rules_path.write_text("Source-bound learning rule one", encoding="utf-8")
    monkeypatch.setattr(pipeline, "RULES_PATH", rules_path)
    first = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert len(calls) == 3
    second = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert len(calls) == 3
    assert all(row["reused_checkpoint"] for row in invocation["job"]["pipeline_usage"])
    assert first["generation_evidence"]["rules_sha256"] == second["generation_evidence"]["rules_sha256"]
    rules_path.write_text("Source-bound learning rule two", encoding="utf-8")
    third = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert len(calls) == 6
    assert third["generation_evidence"]["rules_sha256"] != first["generation_evidence"]["rules_sha256"]


def test_contract_repair_records_both_attempts_and_executable_is_not_repaired(invocation, monkeypatch, chapter):
    bad = draft()
    bad["resources"][0]["params"]["window"] = 99
    calls = providers(monkeypatch, chapter, bad_draft=bad)
    asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert len(calls) == 4
    rows = [row for row in invocation["job"]["pipeline_usage"] if row["stage"] == "draft_1"]
    assert [row["attempt"] for row in rows] == [0, 1]
    assert all(row["total_tokens"] == 20 for row in rows)
    invocation["job"]["input_revision_id"] = "different-revision"
    bad["resources"][0]["python"] = "unsafe fixture content"
    calls = providers(monkeypatch, chapter, bad_draft=bad)
    with pytest.raises(AppError) as caught:
        asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert caught.value.code == "PIPELINE_VALIDATION_FAILED"
    assert [call["task"] for call in calls] == ["interaction_planning", "interaction_draft_1"]
    assert "unsafe fixture content" not in json.dumps(invocation["job"])


def test_local_mode_never_claims_model_review(invocation, monkeypatch):
    async def forbidden(*args, **kwargs):
        raise AssertionError("local mode called a model")
    monkeypatch.setattr(OpenAIProvider, "generate_json", forbidden)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", forbidden)
    invocation["body"].dry_run = True
    invocation["settings"].openai_api_key = invocation["settings"].deepseek_api_key = None
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    evidence = result["generation_evidence"]
    assert evidence["review_report"]["verdict"] == "not_run"
    assert evidence["revision_report"]["reason"] == "not_run_local_mode"
    assert all(row["origin"] == "template" for row in result["resources"] if row.get("blueprint_item_id"))
    assert invocation["job"]["pipeline_usage"] == []


def test_review_curve_sampling_is_explicit_but_saved_output_stays_complete():
    full = {"items": [{"output": pipeline.sir({"days": 365})}], "passed": True}
    compact = pipeline.compact_execution_report(full)
    series = compact["items"][0]["output"]["series"]
    assert series["sampled"] is True and series["total_count"] == 3651
    assert len(series["samples"]) == 41
    assert series["samples"][0]["index"] == 0 and series["samples"][-1]["index"] == 3650
    assert len(full["items"][0]["output"]["series"]) == 3651
    assert compact["items"][0]["output"]["peak_infected"] == full["items"][0]["output"]["peak_infected"]


def test_new_jobs_default_to_design_review_legacy_is_explicit():
    assert GenerationJobRequest(operation="qmd_to_resources").pipeline_version == pipeline.PIPELINE_VERSION
    assert GenerationJobRequest(operation="qmd_to_resources", pipeline_version="legacy-v1").pipeline_version == "legacy-v1"


def test_teacher_requirements_reach_every_model_stage_and_change_checkpoints(invocation, monkeypatch, chapter):
    calls = providers(monkeypatch, chapter)
    invocation["body"] = GenerationJobRequest(operation="qmd_to_resources", authoring_requirements="用咖啡店经营案例，对照正常和失效情境")
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert result["generation_evidence"]["authoring_requirements"] == invocation["body"].authoring_requirements
    for call in calls:
        request = json.loads(call["user"])
        assert request["teacher_authoring_requirements"] == invocation["body"].authoring_requirements
        assert request["courseware_reference_profile"] == pipeline.AUTHORING_PROFILE
        if call["task"] == "interaction_reviewing":
            assert "顶层questions" in request["review_scope"]
    count = len(calls)
    invocation["body"].authoring_requirements = "改用零售库存案例"
    asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert len(calls) == count * 2, "Changed requirements must not reuse another brief's model output"


@pytest.mark.parametrize("answer,expected", [("A", 0), ("B", 1), ("未来值", 1)])
def test_supporting_quiz_records_every_choice_and_feedback(chapter, answer, expected):
    plan = quiz_plan(chapter)
    resource = quiz_draft()["resources"][0]
    resource["questions"][0]["answer"] = answer
    report = pipeline.execute_resources([resource], plan, chapter)
    assert report["passed"] is True, report
    row = report["items"][0]
    assert row["tested_runtime"] == "registered-supporting-checks"
    assert row["browser_ui_tested"] is False
    question = row["output"]["questions"][0]
    assert question["answer_index"] == expected
    assert [choice["correct"] for choice in question["choices"]] == [i == expected for i in range(2)]
    assert "回答正确。" in question["choices"][expected]["feedback"]
    assert "再思考一下。" in question["choices"][1-expected]["feedback"]
    assert row["design_cases"][0]["status"] == "executed"


@pytest.mark.parametrize("mutation", ["numeric_answer", "missing_explanation", "nested_questions"])
def test_invalid_quiz_contract_cannot_pass_supporting_checks(chapter, mutation):
    resource = quiz_draft()["resources"][0]
    if mutation == "numeric_answer":
        resource["questions"][0]["answer"] = 0
    elif mutation == "missing_explanation":
        resource["questions"][0]["explanation"] = ""
    else:
        resource["params"] = {"questions": resource.pop("questions")}
    report = pipeline.execute_resources([resource], quiz_plan(chapter), chapter)
    assert report["passed"] is False
    assert report["items"][0]["errors"]


def test_static_chart_checks_default_and_changed_data_without_claiming_simulation(chapter):
    plan = quiz_plan(chapter)
    item = plan["items"][0]
    item.update(template_id="chart-v1", test_cases=[{"name":"对照数据", "parameter_changes_json":'{"series":[{"name":"连接数","values":[4,1,1]}]}', "expected_behavior":"显示对照值"}])
    resource = {"id":"quiz_1", "blueprint_item_id":"quiz_1", "type":"interactive_content", "template_id":"chart-v1", "template_version":"1", "source_block_id":"paragraph_1",
                "params":{"series":[{"name":"连接数","values":[2,2,2]}],"labels":["甲","乙","丙"]}}
    report = pipeline.execute_resources([resource], plan, chapter)
    assert report["passed"] is True
    row = report["items"][0]
    assert row["output"]["computed_simulation"] is False
    assert row["design_cases"][0]["output"]["series"][0]["values"] == [4,1,1]
    item["test_cases"][0]["parameter_changes_json"] = '{"labels":["错位"]}'
    assert pipeline.execute_resources([resource], plan, chapter)["passed"] is False
    resource["params"]["labels"] = ["错位"]
    assert pipeline.execute_resources([resource], plan, chapter)["items"][0]["errors"]


@pytest.mark.parametrize("changes", [{}, {"alpha": .9}, {"window": 2}, {"presets": []}])
def test_empty_or_inactive_input_changes_do_not_count_as_interaction_test(chapter, changes):
    plan = blueprint(chapter)
    plan["items"][0]["test_cases"][0]["parameter_changes_json"] = json.dumps(changes)
    report = pipeline.execute_resources(draft()["resources"], plan)
    assert report["passed"] is False
    assert report["items"][0]["design_cases"][0]["effective_input_changes"] == []


def test_effective_input_can_have_same_output_for_legitimate_constant_sequence(chapter):
    resource = draft()["resources"][0]
    resource["params"]["values"] = [2, 2, 2, 2]
    plan = blueprint(chapter)
    plan["items"][0]["test_cases"][0]["parameter_changes_json"] = '{"method":"ses","alpha":0}'
    report = pipeline.execute_resources([resource], plan)
    assert report["passed"] is True
    assert report["items"][0]["design_cases"][0]["effective_input_changes"] == ["alpha", "method"]


def test_final_review_requires_specific_resolution_of_every_blocking_issue(chapter):
    prior = review("revise")
    assert pipeline.validate_review(review(), chapter, blueprint(chapter), prior)
    assert not pipeline.validate_review(review(resolved=True), chapter, blueprint(chapter), prior)
    invented = review(resolved=True)
    invented["resolved_issues"][0]["issue_id"] = "never_reported"
    assert pipeline.validate_review(invented, chapter, blueprint(chapter), prior)
    prior["issues"][0]["source_block_ids"] = ["heading_1"]
    assert pipeline.validate_review(prior, chapter, blueprint(chapter))

def test_gap_resolution_is_automatic_and_links_real_resources(invocation, monkeypatch, chapter):
    plan = blueprint(chapter)
    plan['capability_gaps'] = [{'source_block_ids':['paragraph_1'], 'topic':'预测分布',
        'requested_mechanism':'随机种子蒙特卡洛预测', 'reason':'当前没有随机预测执行器'}]
    calls = []
    async def gpt(self, **kwargs):
        calls.append(kwargs['task'])
        if kwargs['task'] == 'interaction_planning': return deepcopy(plan)
        if kwargs['task'] == 'interaction_gap_resolution':
            return {'actions':[{'gap_index':0,'action':'在现有回测实验说明随机预测与历史回测的区别',
                'limitation':'未运行随机预测','resource_ids':['forecast_1']}], 'additional_items':[]}
        return review()
    async def model(self, **kwargs):
        request=json.loads(kwargs['user'])
        assert request['gap_actions'][0]['resource_ids']==['forecast_1']
        return draft()
    monkeypatch.setattr(OpenAIProvider,'generate_json',gpt)
    monkeypatch.setattr(DeepSeekProvider,'generate_json',model)
    result=asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert calls==['interaction_planning','interaction_gap_resolution','interaction_reviewing']
    assert result['generation_evidence']['gap_resolution']['actions'][0]['resource_ids']==['forecast_1']
    assert '请教师确认' not in ''.join(result['warnings'])


def test_gap_actions_reject_missing_actions_fake_ids_and_unrelated_sources(chapter):
    plan=blueprint(chapter)
    plan['capability_gaps']=[{'source_block_ids':['paragraph_1'],'topic':'模拟','requested_mechanism':'抽样','reason':'缺执行器'}]
    assert pipeline.validate_gap_resolution({'actions':[],'additional_items':[]},chapter,plan)
    action={'gap_index':0,'action':'补说明','limitation':'未运行','resource_ids':['invented']}
    assert pipeline.validate_gap_resolution({'actions':[action],'additional_items':[]},chapter,plan)
    action['resource_ids']=['forecast_1']
    assert pipeline.validate_gap_resolution({'actions':[action],'additional_items':[]},chapter,plan)==[]


def test_revision_synchronizes_incorrect_gap_action_before_final_review(invocation, monkeypatch, chapter):
    plan = blueprint(chapter)
    plan['capability_gaps'] = [{'source_block_ids':['paragraph_1'], 'topic':'预测分布',
        'requested_mechanism':'随机预测', 'reason':'尚无随机预测执行器'}]
    action = {'gap_index':0, 'action':'说明上升序列中残差为负', 'limitation':'未运行随机预测', 'resource_ids':['forecast_1']}
    corrected = {**action, 'action':'说明上升序列中预测偏低，实际减预测的残差为正'}

    async def gpt(self, **kwargs):
        if kwargs['task'] == 'interaction_planning':return deepcopy(plan)
        if kwargs['task'] == 'interaction_gap_resolution':return {'actions':[deepcopy(action)],'additional_items':[]}
        if kwargs['task'] == 'interaction_reviewing':
            issue = review('revise')
            issue['issues'][0].update(problem='gap_resolution.actions 的残差方向错误',requested_fix='同步改进方案，写残差为正')
            return issue
        request = json.loads(kwargs['user'])
        assert request['gap_resolution']['actions'] == [corrected]
        return review(resolved=True)

    async def model(self, **kwargs):
        if kwargs['task'] == 'interaction_revising':
            assert 'revised_gap_actions' in kwargs['schema']['required']
            return {**draft(), 'revised_gap_actions':[corrected]}
        return draft()

    monkeypatch.setattr(OpenAIProvider,'generate_json',gpt)
    monkeypatch.setattr(DeepSeekProvider,'generate_json',model)
    result=asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert result['generation_evidence']['gap_resolution']['actions'] == [corrected]
    assert result['generation_evidence']['final_review_report']['verdict'] == 'pass'


def test_saved_course_refinement_reuses_gap_actions_without_duplicating_added_items(invocation, monkeypatch, chapter):
    plan=blueprint(chapter)
    plan['capability_gaps']=[{'source_block_ids':['paragraph_1'],'topic':'随机预测','requested_mechanism':'随机模拟','reason':'尚无随机预测执行器'}]
    action={'gap_index':0,'action':'增加回测误差说明','limitation':'未运行随机预测','resource_ids':['forecast_1']}
    invocation['job']['refinement_seed']={'resources':draft()['resources'],'generation_evidence':{
        'design_blueprint':plan,'gap_resolution':{'actions':[action],'additional_items':[deepcopy(plan['items'][0])]},
        'final_review_report':review('revise')}}
    invocation['body']=GenerationJobRequest(operation='qmd_to_resources',refine_existing=True,refinement_request='完善误差说明')
    calls=[]
    async def gpt(self,**kwargs):
        calls.append(kwargs['task'])
        assert 'gap_resolution' not in kwargs['task'] and 'planning' not in kwargs['task']
        return review()
    async def model(self,**kwargs):
        calls.append(kwargs['task'])
        return draft()
    monkeypatch.setattr(OpenAIProvider,'generate_json',gpt)
    monkeypatch.setattr(DeepSeekProvider,'generate_json',model)
    result=asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert result['generation_evidence']['gap_resolution']=={'actions':[action],'additional_items':[]}
    assert len(result['generation_evidence']['design_blueprint']['items'])==1
    assert calls==['interaction_reviewing','interaction_revising','interaction_final_review']


def test_refinement_uses_saved_resource_and_revises_even_if_initial_review_passes(invocation, monkeypatch, chapter):
    seed={'resources':draft()['resources'],'generation_evidence':{'design_blueprint':blueprint(chapter),'final_review_report':review('revise')}}
    from app.qmd import _canonical_resources
    custom={'id':'teacher_note','type':'callout','source_block_id':'paragraph_1','title':'教师提示','content':'比较误差与滞后'}
    seed['resources'] += _canonical_resources(chapter) + [custom]
    invocation['job']['refinement_seed']=deepcopy(seed)
    invocation['body']=GenerationJobRequest(operation='qmd_to_resources',refine_existing=True,refinement_request='补充残差解释')
    calls=[]
    async def gpt(self,**kwargs):
        calls.append(kwargs['task'])
        assert 'planning' not in kwargs['task']
        return review()
    async def model(self,**kwargs):
        calls.append(kwargs['task'])
        request=json.loads(kwargs['user'])
        assert request['resources'][0]['params']==seed['resources'][0]['params']
        assert request['refinement_request']=='补充残差解释'
        assert request['previous_saved_review']['verdict']=='revise'
        result=draft();result['resources'][0]['description']='教学模拟；新增残差说明'
        return result
    monkeypatch.setattr(OpenAIProvider,'generate_json',gpt)
    monkeypatch.setattr(DeepSeekProvider,'generate_json',model)
    result=asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert calls==['interaction_reviewing','interaction_revising','interaction_final_review']
    assert result['generation_evidence']['revision_report']['performed']
    assert seed['resources'][0]['description']=='教学模拟，非教材原始数据'
    assert [row for row in result['resources'] if row.get('id')=='teacher_note']==[custom]
    assert len(result['resources'])==len(chapter.blocks)+2
    assert len([row for row in result['resources'] if row.get('content')==chapter.blocks[1].content])==1

def test_second_contract_repair_attempt_recovers_after_a_bad_repair(invocation, monkeypatch, chapter):
    """契约纠正允许 2 次：第一次修复仍不合格时，第二次应带着新错误继续修，而不是直接失败。"""
    calls, repair_attempts = [], {"n": 0}
    broken = draft()
    broken["resources"][0]["params"]["window"] = 99
    good = draft()
    good["resources"][0]["description"] = "教学模拟；回测误差是观测值与过去窗口平均的差。"

    async def gpt(self, **kwargs):
        calls.append({"provider": "gpt", **kwargs})
        task = kwargs["task"]
        if task in {"interaction_planning", "interaction_planning_supplement"}:
            return blueprint(chapter)
        if task == "interaction_reviewing":
            return review("pass")
        if task in {"interaction_final_review", "interaction_final_review_round2"}:
            return review("pass")
        raise AssertionError(task)

    async def deepseek(self, **kwargs):
        calls.append({"provider": "deepseek", **kwargs})
        task = kwargs["task"]
        if task == "interaction_draft_1":
            return deepcopy(broken)
        if task == "interaction_contract_repair":
            repair_attempts["n"] += 1
            return deepcopy(broken if repair_attempts["n"] == 1 else good)
        if task in {"interaction_revising", "interaction_revising_round2"}:
            return deepcopy(good)
        raise AssertionError(task)

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert result["resources"], "第二次纠正成功后应产出资源"
    assert repair_attempts["n"] == 2
    rows = [row for row in invocation["job"]["pipeline_usage"] if row["stage"] == "draft_1"]
    assert [row["attempt"] for row in rows] == [0, 1, 2]
    events = [row for row in invocation["job"].get("pipeline_validation_events", [])
              if row["stage"] == "draft_1" and row["status"] == "repair_requested"]
    assert [row["attempt"] for row in events] == [1, 2]


def test_generation_evidence_records_interaction_plan(invocation, monkeypatch, chapter):
    """确定性交互规划要进证据：覆盖、多样性、待建建议都可审计。"""
    providers(monkeypatch, chapter)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    plan = result["generation_evidence"]["interaction_plan"]
    assert plan is not None
    assert plan["total_sections"] >= 1
    assert plan["covered_sections"] <= plan["total_sections"]
    assert isinstance(plan["modes_used"], list) and isinstance(plan["warnings"], list)
    assert all({"section_id", "title", "patterns", "modes", "pending"} <= set(row) for row in plan["sections"])

def test_design_prompt_injects_premium_structure_and_interaction_vocabulary(invocation, monkeypatch, chapter):
    """参考课件提炼的密度要求与交互语汇必须进入设计/起草提示词，而不是只躺在技能包里。"""
    calls = providers(monkeypatch, chapter)
    asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    systems = "\n".join(str(call.get("system") or "") for call in calls)
    assert "【互动教材要求】" in systems
    assert "交互设计语汇" in systems
    assert "不设统一最低配额" in systems
    assert "文字短段与交互就近穿插" in systems

def test_generation_evidence_records_quality_polish(invocation, monkeypatch, chapter):
    """平台自己精修格式/空标题，并把修复情况写进证据（教师只需最后验收）。"""
    providers(monkeypatch, chapter)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    polish = result["generation_evidence"]["quality_polish"]
    assert isinstance(polish, dict)
    assert "changed_count" in polish and "changed" in polish
    assert polish["changed_count"] >= 0

def test_strict_repairs_fail_then_salvage_recovers_the_candidate(invocation, monkeypatch, chapter):
    """严格修复两轮都失败后，最后一公里救援应把无歧义的结构问题修正并保住整章。"""
    plan, calls = quiz_plan(chapter), []

    async def gpt(self, **kwargs):
        task = kwargs["task"]
        if task in {"interaction_planning", "interaction_planning_supplement"}:
            return plan
        if task == "interaction_reviewing":
            return review("pass")
        if task in {"interaction_final_review", "interaction_final_review_round2"}:
            return review("pass")
        raise AssertionError(task)

    def broken():
        result = quiz_draft()
        resource = result["resources"][0]
        resource["params"] = {"questions": resource.pop("questions")}
        for key in ("source_block_id", "template_version", "data_origin"):
            resource.pop(key, None)
        return result

    async def deepseek(self, **kwargs):
        calls.append(kwargs["task"])
        return broken()

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert [call for call in calls if call == "interaction_contract_repair"] == ["interaction_contract_repair"] * 2
    events = [row for row in invocation["job"].get("pipeline_validation_events", [])
              if row.get("status") == "salvaged"]
    assert events and events[0]["notes"], "救援应留下修正记录"
    resource = next(row for row in result["resources"] if row.get("blueprint_item_id") == "quiz_1")
    assert resource["questions"] and resource["source_block_id"] == "paragraph_1"
