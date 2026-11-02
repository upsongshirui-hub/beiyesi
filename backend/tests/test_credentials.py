"""凭据解析链（T7.2 / §2.7 E1）。

链：① 能力级覆盖 → ② 机构级 → ③ 平台级默认 → ④ 均无则明确报错。
硬约束：**学生侧不依赖教师个人密钥**——落地方式不是"运行时检查教师不能传 key"，
而是**链上根本没有教师作用域**：覆盖表里出现 `teacher:` 之类直接报错。
"""
import json

import pytest

from app.config import Settings
from app.core import AppError
from app.credentials import (BYOK_PRECONDITIONS, FORBIDDEN_SCOPES, OPERATOR_SCOPES, credential_record,
                             describe, load_store, resolve_credential)

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_lesson_review import prepare_candidate
from test_qmd_api import workflow  # noqa: F401  (pytest fixture)


def settings_with_store(tmp_path, payload) -> Settings:
    path = tmp_path / "credentials.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return Settings(credentials_path=str(path))


def test_the_chain_prefers_capability_then_organization_then_platform(tmp_path, monkeypatch):
    monkeypatch.setenv("SCHOOL_KEY", "school-secret")
    monkeypatch.setenv("ORG_KEY", "org-secret")
    platform = settings_with_store(tmp_path, {
        "capability:lesson.plan": {"env": "SCHOOL_KEY"},
        "organization:" + Settings().tenant_id: {"env": "ORG_KEY"},
    })
    candidates = [("platform", "settings", "platform-secret")]

    chosen = resolve_credential("lesson.plan", settings=platform, candidates=candidates)
    assert (chosen["level"], chosen["source"], chosen["api_key"]) == \
        ("capability", "env:SCHOOL_KEY", "school-secret")

    # 换一个能力：没有能力级覆盖，落到机构级
    chosen = resolve_credential("qmd.design", settings=platform, candidates=candidates)
    assert (chosen["level"], chosen["api_key"]) == ("organization", "org-secret")

    # 覆盖表里指向的环境变量不存在 → 继续往下走，而不是拿空值硬用
    monkeypatch.delenv("SCHOOL_KEY")
    chosen = resolve_credential("lesson.plan", settings=platform, candidates=candidates)
    assert (chosen["level"], chosen["api_key"]) == ("organization", "org-secret")


def test_the_platform_level_is_the_end_of_the_chain_and_empty_is_an_error(tmp_path):
    platform = settings_with_store(tmp_path, {})
    chosen = resolve_credential("media.tts", settings=platform,
                                candidates=[("platform", "settings", "platform-secret")])
    assert chosen["level"] == "platform"
    with pytest.raises(AppError) as failure:
        resolve_credential("media.tts", settings=platform, candidates=[])
    assert failure.value.code == "CREDENTIAL_MISSING"
    assert failure.value.status == 503
    # required=False 时安静返回，不打断不需要密钥的能力
    assert resolve_credential("eval.python", settings=platform, candidates=[], required=False) is None


def test_a_personal_scope_is_refused_and_explains_the_preconditions(tmp_path):
    """硬约束的落地：链上根本没有教师作用域，写进去就报错。"""
    for scope_name in FORBIDDEN_SCOPES:
        platform = settings_with_store(tmp_path, {f"{scope_name}:someone": {"env": "X"}})
        with pytest.raises(AppError) as failure:
            load_store(platform)
        assert failure.value.code == "CREDENTIAL_SCOPE_FORBIDDEN"
        assert failure.value.status == 403
        assert failure.value.details["preconditions"] == BYOK_PRECONDITIONS
    assert "teacher" not in OPERATOR_SCOPES, "运营方作用域里不许出现教师级"


def test_an_unknown_scope_is_rejected(tmp_path):
    platform = settings_with_store(tmp_path, {"alien:thing": {"env": "X"}})
    with pytest.raises(AppError) as failure:
        load_store(platform)
    assert failure.value.code == "CREDENTIAL_SCOPE_UNKNOWN"
    assert failure.value.details["allowed"] == list(OPERATOR_SCOPES)


def test_a_broken_store_is_an_error_not_a_silent_fallback(tmp_path):
    """覆盖表坏掉时不能静默退回平台级——那会变成"以为在用学校的 key，其实用了平台的"。"""
    path = tmp_path / "credentials.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(AppError) as failure:
        resolve_credential("lesson.plan", settings=Settings(credentials_path=str(path)),
                            candidates=[("platform", "settings", "platform-secret")])
    assert failure.value.code == "CREDENTIALS_UNREADABLE"


def test_records_and_descriptions_never_carry_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("SCHOOL_KEY", "school-secret")
    platform = settings_with_store(tmp_path, {"capability:media.tts": {"env": "SCHOOL_KEY"}})
    resolution = resolve_credential("media.tts", settings=platform)
    record = credential_record(resolution)
    assert record == {"level": "capability", "source": "env:SCHOOL_KEY"}
    assert "school-secret" not in json.dumps(record, ensure_ascii=False)
    described = describe("media.tts", settings=platform)
    assert "school-secret" not in json.dumps(described, ensure_ascii=False)
    assert described["allowed_scopes"] == list(OPERATOR_SCOPES)


def test_the_student_facing_tutor_resolves_on_an_operator_scope(monkeypatch):
    """助教是学生侧能力：它解析出来必须落在运营方作用域，且真的拿到 key。"""
    from ai_zhujiao.peizhi import llm_provider
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dashscope-secret")
    for name in ("qwen", "deepseek"):
        provider = llm_provider(name, platform=Settings())
        if not provider.ready:
            continue
        assert provider.credential_level in OPERATOR_SCOPES, name
        assert provider.credential_level not in FORBIDDEN_SCOPES, name
        assert provider.credential_source


def test_the_job_records_which_credential_level_was_used(workflow, monkeypatch):
    client, _, _, job, _ = prepare_candidate(workflow, monkeypatch, final_pass=True, correct_blueprint=True)
    assert job["status"] == "succeeded", job
    recorded = job["credential"]
    assert recorded["level"] in OPERATOR_SCOPES
    assert set(recorded) == {"level", "source"}, "记录里只许有级别与来源，不许有密钥"
    evidence = ok(client.get(f"/generation-jobs/{job['job_id']}/result"))["generation_evidence"]
    assert evidence["credential"] == recorded


def test_an_unknown_capability_still_reports_the_chain(tmp_path):
    """能力 id 打错时不静默：给出链条，便于排查。"""
    platform = settings_with_store(tmp_path, {})
    with pytest.raises(AppError) as failure:
        resolve_credential("nope.nope", settings=platform)
    assert failure.value.details["chain"] == list(OPERATOR_SCOPES)
