"""生成预设（T2.6 / §2.9 F4）。

预设必须**真的影响生成**，不能是装饰性下拉，所以测试盯三件事：
1. **默认预设与旧的硬编码逐字一致**——不选预设时行为不变，不能"顺手改了标准"；
2. 选了预设，规划阶段的**系统提示词里真的出现该预设的项数与难度要求**，请求体里也带上它
   （提示词与请求体都进检查点缓存身份，所以换预设不会复用旧方案的缓存）；
3. 选用结果（含 `PRESET_VERSION`）写进 evidence 与任务视图，事后可追溯。
"""
import json

import pytest
from fastapi.testclient import TestClient

from app import lesson_pipeline as pipeline
from app.core import AppError
from app.presets import (DEFAULT_PRESET_ID, PRESET_VERSION, PRESETS, list_presets,
                         planning_instruction, planning_scope_warning, preset_evidence,
                         resolve_preset)

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_lesson_review import prepare_candidate
from test_qmd_api import workflow  # noqa: F401  (pytest fixture)


def test_the_default_preset_reproduces_the_old_hardcoded_target():
    """不选预设时，提示词里那句必须是原来的"12 至 24 项"。"""
    default = resolve_preset(None)
    assert default["id"] == DEFAULT_PRESET_ID
    assert planning_instruction(default) == (
        "优先设计12至24项少而深入、分布在相关小节的高价值活动；"
        "篇幅短或可支持主题少时允许更少，不能为了数量机械铺满。")
    assert resolve_preset("")["id"] == DEFAULT_PRESET_ID
    assert resolve_preset("  ")["id"] == DEFAULT_PRESET_ID


def test_an_unknown_preset_is_rejected_with_the_available_list():
    with pytest.raises(AppError) as failure:
        resolve_preset("does-not-exist")
    assert failure.value.code == "UNKNOWN_PRESET"
    assert failure.value.status == 422
    assert failure.value.details["preset_id"] == "does-not-exist"
    assert set(failure.value.details["available"]) == set(PRESETS)


def test_each_preset_targets_its_own_range_and_difficulty():
    for preset_id, preset in PRESETS.items():
        instruction = planning_instruction(preset)
        low, high = preset["resource_target"]["min"], preset["resource_target"]["max"]
        assert f"优先设计{low}至{high}项" in instruction, preset_id
        assert low < high
    # 入门预设的活动数确实比进阶少：这才是"预设不同、结果不同"的可检验含义。
    assert PRESETS["undergrad-intro"]["resource_target"]["max"] < PRESETS["graduate-advanced"]["resource_target"]["max"]


def test_scope_drift_is_a_warning_not_a_failure():
    preset = resolve_preset("undergrad-intro")  # 8–16
    low, high = preset["resource_target"]["min"], preset["resource_target"]["max"]
    assert planning_scope_warning(preset, low) is None
    assert planning_scope_warning(preset, high) is None
    fewer = planning_scope_warning(preset, low - 1)
    more = planning_scope_warning(preset, high + 1)
    assert fewer and f"{low}–{high}" in fewer and "属正常" in fewer
    assert more and str(high + 1) in more


def test_evidence_carries_the_preset_and_its_version():
    record = preset_evidence(resolve_preset("graduate-advanced"))
    assert record["id"] == "graduate-advanced"
    assert record["version"] == PRESET_VERSION
    assert record["difficulty"] == "advanced"
    assert record["resource_target"] == {"min": 16, "max": 30}


def test_capabilities_expose_the_presets_and_default(workflow):
    _, _, factory = workflow
    client = factory()
    capabilities = ok(client.get("/generation-capabilities"))
    assert capabilities["default_preset_id"] == DEFAULT_PRESET_ID
    assert capabilities["preset_version"] == PRESET_VERSION
    presets = capabilities["generation_presets"]
    assert presets and presets[0]["id"] == DEFAULT_PRESET_ID, "默认预设排在最前"
    assert presets[0]["default"] is True
    assert {item["id"] for item in presets} == set(list_presets()[i]["id"] for i in range(len(presets)))
    assert all(item["resource_target"]["min"] < item["resource_target"]["max"] for item in presets)


def test_the_chosen_preset_really_reaches_the_planning_prompt(workflow, monkeypatch):
    """最强的一条：拦截真实的 provider 调用，看规划阶段的提示词与请求体。"""
    from app import qmd as qmd_module

    seen: dict = {}
    original = qmd_module._provider_call

    async def capture(provider, *, system, user, schema, task, **rest):
        if task == "interaction_planning":
            seen["system"] = system
            seen["user"] = json.loads(user)
        return await original(provider, system=system, user=user, schema=schema, task=task, **rest)

    monkeypatch.setattr(qmd_module, "_provider_call", capture)
    prepare_candidate(workflow, monkeypatch, preset_id="undergrad-intro")

    assert seen, "规划阶段必须真的调用过模型"
    assert "优先设计8至16项" in seen["system"], "预设的资源数量必须进规划提示词"
    assert "面向入门学习者" in seen["system"], "难度要求也要进提示词"
    assert seen["user"]["generation_preset"]["id"] == "undergrad-intro"
    assert seen["user"]["generation_preset"]["version"] == PRESET_VERSION
    assert pipeline.PIPELINE_VERSION  # 与流水线版本解耦命名，避免误用


def test_the_preset_is_recorded_in_the_job_and_the_evidence(workflow, monkeypatch):
    client, source_id, _, job, _ = prepare_candidate(
        workflow, monkeypatch, final_pass=True, correct_blueprint=True, preset_id="vocational-practice")

    assert job["status"] == "succeeded", job
    assert job["preset"]["id"] == "vocational-practice", "任务视图里能看到本次用的预设"
    assert job["preset"]["version"] == PRESET_VERSION
    result = ok(client.get(f"/generation-jobs/{job['job_id']}/result"))
    recorded = result["generation_evidence"]["preset"]
    assert recorded["id"] == "vocational-practice"
    assert recorded["difficulty"] == "practice"
    assert recorded["planned_items"] == len(result["generation_evidence"]["design_blueprint"]["items"]), \
        "evidence 要能说清实际规划了多少项"


def test_a_bad_preset_id_is_refused_before_the_job_starts(workflow):
    """未知预设要在创建任务时 422，而不是让后台任务跑到一半才失败。"""
    from test_qmd_api import confirm, uploaded

    client = workflow[2]()
    source_id, source = uploaded(client)
    confirm(client, source_id, source)
    response = client.post("/generation-jobs", {"source_version_id": source_id,
                                                "operation": "qmd_to_resources", "preset_id": "nope"})
    assert response.status_code == 422
    assert response.json()["code"] == "UNKNOWN_PRESET"
    assert response.json()["details"]["preset_id"] == "nope"
