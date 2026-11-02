"""模型用量统计与阈值告警（T8.1）。

端点直接读持久化的 `job_*.json`，所以测试按同样的形状写入任务文件，
就能精确控制所有者、租户、日期与 usage 字段名。
"""
import json
from datetime import datetime, timedelta, timezone

from test_m1 import ok, setup, teacher


def _write_job(store, *, name, owner_id, tenant_id, operation, usage, day=None):
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stamp = f"{day}T02:00:00+00:00"
    path = store.storage_dir / f"{name}.json"
    path.write_text(json.dumps({
        "job_id": name, "source_document_id": "src_usage", "operation": operation,
        "status": "succeeded", "created_at": stamp, "completed_at": stamp,
        "owner_id": owner_id, "tenant_id": tenant_id, "usage": usage,
    }, ensure_ascii=False), encoding="utf-8")
    return path


def _seed(store, tenant_id, instructor_id, other_id):
    """两个供应商风格的 usage 字段名 + 一个检查点复用记录。"""
    _write_job(store, name="job_usage_a", owner_id=instructor_id, tenant_id=tenant_id,
               operation="word_to_qmd",
               usage=[{"chunk": 1, "input_tokens": 100, "output_tokens": 20,
                       "input_tokens_details": {"cached_tokens": 30}},
                      {"chunk": 2, "reused_checkpoint": True, "validation_status": "passed"}])
    _write_job(store, name="job_usage_b", owner_id=instructor_id, tenant_id=tenant_id,
               operation="qmd_to_resources",
               usage=[{"stage": "planning", "prompt_tokens": 50, "completion_tokens": 10}])
    _write_job(store, name="job_usage_c", owner_id=other_id, tenant_id=tenant_id,
               operation="word_to_qmd",
               usage=[{"chunk": 1, "input_tokens": 7, "output_tokens": 3}])
    # 另一个租户的任务绝不能出现在本租户的报表里。
    _write_job(store, name="job_usage_other_tenant", owner_id=instructor_id,
               tenant_id="00000000-0000-0000-0000-000000000000",
               operation="word_to_qmd",
               usage=[{"chunk": 1, "input_tokens": 999, "output_tokens": 999}])


def test_usage_summary_counts_only_real_calls_and_isolates_teachers(setup):
    app, settings, admin, factory = setup
    instructor, instructor_member = teacher(admin, factory)
    _, other_member = teacher(admin, factory, name="teacher2")
    store = app.state.qmd_store
    _seed(store, settings.tenant_id, instructor_member["member_id"], other_member["member_id"])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # 教师只看自己的：检查点复用不计调用；两种供应商字段名都能读到。
    mine = ok(instructor.get("/usage/summary?days=30"))
    assert mine["scope"] == "self"
    assert mine["jobs_counted"] == 2
    assert mine["totals"] == {"calls": 2, "input_tokens": 150, "output_tokens": 30,
                              "cached_tokens": 30, "total_tokens": 180}
    assert mine["by_day"] == [{"day": today, "calls": 2, "input_tokens": 150, "output_tokens": 30,
                               "cached_tokens": 30, "total_tokens": 180}]
    assert {item["operation"] for item in mine["by_operation"]} == {"word_to_qmd", "qmd_to_resources"}
    # 只告警、不限制：端点永远不阻断。
    assert mine["limit"]["enforced"] is False
    assert mine["warning"] is None


def test_admin_sees_the_whole_tenant_but_not_other_tenants(setup):
    app, settings, admin, factory = setup
    _, instructor_member = teacher(admin, factory)
    _, other_member = teacher(admin, factory, name="teacher2")
    _seed(app.state.qmd_store, settings.tenant_id,
          instructor_member["member_id"], other_member["member_id"])

    tenant = ok(admin.get("/usage/summary?days=30"))
    assert tenant["scope"] == "tenant"
    assert tenant["jobs_counted"] == 3
    assert tenant["totals"]["calls"] == 3
    assert tenant["totals"]["total_tokens"] == 190


def test_daily_threshold_raises_a_warning_without_blocking(setup):
    app, settings, admin, factory = setup
    instructor, instructor_member = teacher(admin, factory)
    _, other_member = teacher(admin, factory, name="teacher2")
    store = app.state.qmd_store
    _seed(store, settings.tenant_id, instructor_member["member_id"], other_member["member_id"])
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # 默认 0 = 不告警。
    assert ok(instructor.get("/usage/summary?days=30"))["limit"]["configured"] is False

    app.state.settings.usage_daily_token_warning = 100
    warned = ok(instructor.get("/usage/summary?days=30"))
    assert warned["limit"] == {"daily_token_warning": 100, "configured": True, "enforced": False}
    assert warned["warning"]["day"] == today
    assert warned["warning"]["total_tokens"] == 180
    assert "不限制用量" in warned["warning"]["message"]
    # 告警不影响读取到的用量本身。
    assert warned["totals"]["total_tokens"] == 180

    # 阈值高于实际用量时没有告警。
    app.state.settings.usage_daily_token_warning = 10_000
    assert ok(instructor.get("/usage/summary?days=30"))["warning"] is None


def test_window_boundary_includes_and_excludes_by_age(setup):
    app, settings, admin, factory = setup
    instructor, instructor_member = teacher(admin, factory)
    day = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%d")
    _write_job(app.state.qmd_store, name="job_usage_40d", owner_id=instructor_member["member_id"],
               tenant_id=settings.tenant_id, operation="word_to_qmd",
               usage=[{"chunk": 1, "input_tokens": 500, "output_tokens": 500}], day=day)

    recent = ok(instructor.get("/usage/summary?days=30"))
    assert recent["jobs_counted"] == 0
    assert recent["totals"]["total_tokens"] == 0

    wide = ok(instructor.get("/usage/summary?days=60"))
    assert wide["jobs_counted"] == 1
    assert wide["totals"]["total_tokens"] == 1000
    assert wide["by_day"][0]["day"] == day
