"""全局付费并发 / 日额度闸门（问题清单 P0-13）。

背景：平台此前只有“单任务内部并发”和“按记录 TTS 信号量”，没有全局上限；
一次误操作或重试风暴会直接把钱烧掉。这里验证闸门在**创建任务前**生效，
并且超限时返回可读的 429（而不是把请求放进去再失败）。
"""
import pytest

from app.budget import assert_paid_capacity, concurrency_limit, daily_job_limit

from test_m1 import error, ok, setup, teacher
from test_qmd_api import sample_docx
from test_generation_cancel import _upload_and_confirm


def test_limits_are_environment_driven(monkeypatch):
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "3")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "17")
    assert concurrency_limit() == 3
    assert daily_job_limit() == 17
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "not-a-number")
    assert concurrency_limit() == 8  # 非法值回退默认，不能变成“无限制”


def test_concurrency_gate_blocks_a_second_active_job(setup, monkeypatch):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")

    app.state.qmd_store.create_job(source_id, "word_to_qmd", "design-review-v1")
    response = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd",
        "pipeline_version": "design-review-v1"})
    error(response, 429, "PAID_CONCURRENCY_EXCEEDED")
    body = response.json()
    assert "上限" in body["message"]
    assert body["details"]["limit"] == 1
    # 失败请求不能真的建出任务
    assert len(app.state.qmd_store._jobs) == 1


def test_daily_gate_blocks_after_the_configured_number_of_jobs(setup, monkeypatch):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "1")
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "0")

    first = app.state.qmd_store.create_job(source_id, "word_to_qmd", "design-review-v1")
    app.state.qmd_store.update_job(first["job_id"], status="succeeded")

    response = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd",
        "pipeline_version": "design-review-v1"})
    error(response, 429, "PAID_DAILY_LIMIT_EXCEEDED")
    assert response.json()["details"]["limit"] == 1


def test_gate_is_a_no_op_when_limits_are_disabled(setup, monkeypatch):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "0")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    from types import SimpleNamespace
    request = SimpleNamespace(app=SimpleNamespace(state=app.state))
    usage = assert_paid_capacity(request, action="测试")
    assert usage["concurrency_limit"] == 0 and usage["daily_limit"] == 0
