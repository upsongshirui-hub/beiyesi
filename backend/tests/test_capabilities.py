"""能力注册表与任务级模型路由（T7.1 / §4.2、§2.8 E4）。

关键的三条：
1. 目录**不能与实现脱节**——每个 implemented 能力的实现路径必须真的能解析到；
2. **教师不可选模型**必须可机器验证（接口层 extra="forbid" 堵住 provider/model）；
3. **能力版本必须进检查点缓存身份**——否则实现升级后旧检查点会被静默复用。
   第 3 条不是理论：T1.3 刚把公式从线性文本换成 LaTeX。
"""
import importlib

import pytest

from app.capabilities import (CAPABILITIES, CAPABILITY_VERSION, REQUIRED_FIELDS, catalog,
                              capability_versions, implemented_capabilities, resolve_capability)
from app.core import AppError
from app.lesson_pipeline import stage_identity, _hash

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_lesson_review import prepare_candidate
from test_qmd_api import confirm, uploaded, workflow  # noqa: F401  (pytest fixture)


def test_every_entry_carries_the_contract_fields():
    for capability_id, entry in CAPABILITIES.items():
        for field in REQUIRED_FIELDS:
            assert field in entry, f"{capability_id} 缺字段 {field}"
        assert entry["kind"] in {"deterministic", "generative", "hybrid"}, capability_id
        assert isinstance(entry["implemented"], bool), capability_id
        assert entry["evidence_fields"], capability_id
        assert entry["version"], capability_id


def test_an_implemented_capability_points_at_something_that_really_exists():
    """目录最怕写成"计划即现状"。implemented 的实现路径必须解析得到。"""
    for capability_id in implemented_capabilities():
        target = CAPABILITIES[capability_id]["implementation"]
        assert target, capability_id
        module_name, _, attribute = target.partition("+")[0].rpartition(".")
        module = importlib.import_module(module_name)
        assert hasattr(module, attribute), f"{capability_id} 声称实现了 {target}，但解析不到"


def test_unimplemented_capabilities_say_so_and_refuse_to_run():
    for capability_id in ("doc.parse.pdf.ocr", "media.video"):
        entry = CAPABILITIES[capability_id]
        assert entry["implemented"] is False
        assert entry["implementation"] is None
        assert entry["blocked_by"], "未实现的能力必须写明卡在哪一项"
    with pytest.raises(AppError) as failure:
        resolve_capability("doc.parse.pdf.ocr", None)
    assert failure.value.code == "CAPABILITY_NOT_IMPLEMENTED"
    assert failure.value.status == 503
    assert failure.value.details["blocked_by"] == "T1.1"


def test_routing_resolves_settings_without_leaking_keys():
    from app.config import Settings
    resolved = resolve_capability("media.tts", Settings())
    assert resolved["provider"] == "bailian-cosyvoice"
    assert resolved["version"] == CAPABILITIES["media.tts"]["version"]
    assert resolved["model"] and resolved["voice"]
    assert "api_key" not in resolved, "路由结果不许带密钥"
    assert not any("key" in field for field in resolved), "连字段名都不许暗示密钥"


def test_a_missing_fallback_is_reported_instead_of_faked():
    """今天每个生成能力只有一个真实 provider：不许假装切到了第二家。"""
    from app.config import Settings
    with pytest.raises(AppError) as failure:
        resolve_capability("lesson.plan", Settings(), failure="timeout")
    assert failure.value.code == "NO_FALLBACK_PROVIDER"
    assert failure.value.details["order"] == ["openai-relay"]


def test_an_unknown_capability_is_rejected():
    with pytest.raises(AppError) as failure:
        resolve_capability("does.not.exist", None)
    assert failure.value.code == "UNKNOWN_CAPABILITY"
    assert "media.tts" in failure.value.details["available"]


def test_the_capability_version_changes_the_checkpoint_identity(monkeypatch):
    """实现升级后旧检查点必须失效——否则产出变了却复用了旧结果。"""
    base = dict(pipeline_version="p", registry_hash="r", rules_hash="s", system="sys",
                stage="planning", provider="m", base_url="u", owner="o", revision="rev", user="{}")
    before = _hash(stage_identity(**base))
    monkeypatch.setitem(CAPABILITIES["qmd.design"], "version", "999")
    after = _hash(stage_identity(**base))
    assert before != after, "能力版本变了，缓存身份必须跟着变"
    assert stage_identity(**base)["capabilities"]["qmd.design"] == "999"


def test_the_teacher_cannot_choose_a_provider_or_model(workflow):
    client = workflow[2]()
    source_id, source = uploaded(client)
    confirm(client, source_id, source)
    for field in ({"model": "gpt-4"}, {"provider": "deepseek"}, {"capability": "media.tts"}):
        response = client.post("/generation-jobs", {"source_version_id": source_id,
                                                    "operation": "qmd_to_resources", **field})
        assert response.status_code == 422, f"{field} 不该被接受"
        assert response.json()["code"] == "VALIDATION_ERROR"


def test_capabilities_are_exposed_read_only(workflow):
    _, _, factory = workflow
    client = factory()
    payload = ok(client.get("/generation-capabilities"))
    assert payload["capability_version"] == CAPABILITY_VERSION
    catalog_ids = {item["capability_id"] for item in payload["capabilities"]}
    assert catalog_ids == set(CAPABILITIES)
    assert "media.tts" in payload["implemented_capabilities"]
    assert "media.video" not in payload["implemented_capabilities"]
    assert not any("api_key" in item or "key_setting" in item for item in payload["capabilities"]), \
        "目录里不许出现任何密钥字段"


def test_the_evidence_records_which_capabilities_produced_the_lesson(workflow, monkeypatch):
    client, _, _, job, _ = prepare_candidate(workflow, monkeypatch, final_pass=True, correct_blueprint=True)
    assert job["status"] == "succeeded", job
    evidence = ok(client.get(f"/generation-jobs/{job['job_id']}/result"))["generation_evidence"]
    assert evidence["capabilities"] == capability_versions()
    assert catalog()  # 目录本身可枚举
