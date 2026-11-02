"""教师主动取消生成任务（T4.1）。

取消是协作式的：排队中的任务立刻落为 cancelled；运行中的任务先置
cancel_requested，由阶段边界与批次边界接手停止，已完成成果与缓存保留。
"""
import asyncio
from types import SimpleNamespace

from app.qmd import GenerationJobRequest, _run_generation

from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _upload_and_confirm(instructor):
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    source_id = uploaded["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in uploaded["parse_result"]["chapters"]],
        "include_full_text": True,
        "course_title": "经济数据分析",
        "chapter_title": "第6章 时间序列预测",
        "audience": "本科生",
        "learning_objectives": ["解释移动平均"],
    }))
    return source_id


def test_teacher_cancels_a_queued_job_and_it_is_idempotent(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)

    # 直接建一个"排队中"的任务，模拟尚未被后台取走的生成任务。
    job = app.state.qmd_store.create_job(source_id, "word_to_qmd", "design-review-v1")
    assert job["status"] == "queued"

    cancelled = ok(instructor.write(f"/generation-jobs/{job['job_id']}/cancel", {}))
    assert cancelled["status"] == "cancelled"
    assert cancelled["error_code"] == "GENERATION_CANCELLED"
    assert cancelled["cancel_requested"] is True
    assert cancelled["completed_at"]

    # 幂等：再次取消不报错，状态与完成时间不变。
    again = ok(instructor.write(f"/generation-jobs/{job['job_id']}/cancel", {}))
    assert again["status"] == "cancelled"
    assert again["completed_at"] == cancelled["completed_at"]

    # 其他教师看不到、也取消不了这个任务。
    outsider, _ = teacher(admin, factory, name="teacher2")
    assert outsider.write(f"/generation-jobs/{job['job_id']}/cancel", {}).status_code == 404
    assert outsider.get(f"/generation-jobs/{job['job_id']}").status_code == 404


def test_running_job_keeps_status_until_the_next_checkpoint(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, "word_to_qmd", "design-review-v1")
    store.update_job(job["job_id"], status="running")
    assert store.job(job["job_id"]).get("cancel_requested") is None

    pending = ok(instructor.write(f"/generation-jobs/{job['job_id']}/cancel", {}))
    # 运行中的任务不会立刻变成 cancelled，而是留下标志等检查点接手。
    assert pending["status"] == "running"
    assert pending["cancel_requested"] is True
    assert store.job(job["job_id"])["cancel_requested"] is True


def test_cancelled_run_is_recorded_as_cancelled_not_failed(setup):
    """检查点命中时，任务必须落为 cancelled，而不是 failed。"""
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, "word_to_qmd", "design-review-v1")
    store.update_job(job["job_id"], status="running", cancel_requested=True)

    body = GenerationJobRequest(source_document_id=source_id, operation="word_to_qmd")
    result = asyncio.run(_run_generation(job, body, SimpleNamespace(app=app), store))

    assert result["status"] == "cancelled"
    assert result["error_code"] == "GENERATION_CANCELLED"
    assert "取消" in result["error_message"]
    # 取消不是失败：不能落 GENERATION_FAILED，也不能覆盖已保存的成果。
    assert result.get("error_kind") is None
