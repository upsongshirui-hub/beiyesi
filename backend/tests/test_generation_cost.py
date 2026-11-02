"""生成过程中的实时用量与费用（T4.3）。

教师要在生成过程中就看到"已经花了多少"，所以任务视图必须带上 `usage_summary`；
而它必须与事后报表 `/usage/summary` 用同一套口径，否则两个数字会互相打脸——
这里同时钉住这两件事。
"""
import json

from app import qmd as qmd_module

from test_batch_retry import _EchoProvider, _prepare, _two_batches
from test_m1 import ok, setup, teacher


def test_the_job_view_reports_live_tokens_and_cost(setup, monkeypatch, tmp_path):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    _two_batches(monkeypatch)
    monkeypatch.setattr(qmd_module, "OpenAIProvider", _EchoProvider)

    _EchoProvider.calls = []
    created = ok(instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd"}), allowed=(200, 202))
    # 刚创建时还没有任何调用；单价表未配置就如实说明，而不是显示 0 元。
    assert created["usage_summary"]["calls"] == 0
    assert created["usage_summary"]["cost"] == {"configured": False}

    detail = ok(instructor.get(f"/generation-jobs/{created['job_id']}"))
    summary = detail["usage_summary"]
    assert summary["calls"] == 2, "两批各调用一次模型"
    assert summary["input_tokens"] == 20 and summary["output_tokens"] == 10
    assert summary["total_tokens"] == 30

    # 实时视图与事后报表必须给出同一个数字。
    report = ok(instructor.get("/usage/summary?days=30"))
    assert report["totals"]["total_tokens"] == summary["total_tokens"]
    assert report["totals"]["calls"] == summary["calls"]

    # 配置单价表后，同一个任务立刻能看到金额（每百万 token 1 元 → 30 token = 30 元）。
    table = tmp_path / "price.json"
    table.write_text(json.dumps({"currency": "CNY", "input_per_million": 1000000,
                                 "output_per_million": 1000000}), encoding="utf-8")
    app.state.settings.model_price_table_path = str(table)
    priced = ok(instructor.get(f"/generation-jobs/{created['job_id']}"))
    assert priced["usage_summary"]["cost"] == {"configured": True, "currency": "CNY",
                                               "amount": 30.0}


def test_cancelling_also_returns_the_live_usage(setup, monkeypatch):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, "word_to_qmd", "design-review-v1")
    store.update_job(job["job_id"], status="running",
                     usage=[{"chunk": 1, "input_tokens": 7, "output_tokens": 3}])

    cancelled = ok(instructor.write(f"/generation-jobs/{job['job_id']}/cancel", {}))
    assert cancelled["usage_summary"]["total_tokens"] == 10
    assert cancelled["usage_summary"]["cost"] == {"configured": False}


def test_reused_checkpoints_do_not_inflate_the_live_cost(setup):
    """复用检查点与本地保留不该计入调用次数，否则教师会以为白花了钱。"""
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, "word_to_qmd", "design-review-v1")
    store.update_job(job["job_id"], status="succeeded",
                     usage=[{"chunk": 1, "reused_checkpoint": True, "input_tokens": 999,
                             "output_tokens": 999},
                            {"chunk": 2, "local_preservation": True},
                            {"chunk": 3, "input_tokens": 5, "output_tokens": 1}])

    summary = ok(instructor.get(f"/generation-jobs/{job['job_id']}"))["usage_summary"]
    assert summary["calls"] == 1, "只有真正调用模型的那一批计入"
    # 复用检查点记录里的 999 是过去那一次调用的历史 token，不能重复计费。
    assert summary["input_tokens"] == 5 and summary["total_tokens"] == 6
    assert summary["cost"] == {"configured": False}
