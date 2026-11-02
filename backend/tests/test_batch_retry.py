"""批次级重试与跳批（T4.2 / §4.9 问题 1）。

原实现里单批校验失败只能"重试当前步骤"（整段 operation 再来一次）。这里钉住新契约：
只重跑指定的批次，其余批次原样保留、不重复付费，且结果 QMD 仍按原顺序完整。
"""
import json

from app import qmd as qmd_module

from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _prepare(instructor):
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    source_id = uploaded["source_document_id"]
    ok(instructor.write(f"/source-document-versions/{source_id}/confirm-outline", {
        "chapter_ids": [item["id"] for item in uploaded["parse_result"]["chapters"]],
        "include_full_text": True,
        "course_title": "经济数据分析", "chapter_title": "第6章 时间序列预测",
        "audience": "本科生", "learning_objectives": ["解释移动平均"],
    }))
    return source_id


def _two_batches(monkeypatch):
    """把样例文档强行拆成两批，才能验证"只重跑一批"的行为。"""
    original = qmd_module._qmd_chunks

    def split(document, **kwargs):
        chunks = original(document, **kwargs)
        if len(chunks) != 1 or len(document.blocks) < 2:
            return chunks
        half = len(document.blocks) // 2
        return [document.model_copy(update={"blocks": document.blocks[:half]}),
                document.model_copy(update={"blocks": document.blocks[half:]})]

    monkeypatch.setattr(qmd_module, "_qmd_chunks", split)


class _EchoProvider:
    """把收到的批次原样回显，并记录每一批实际发了哪些块。"""

    calls: list[list[str]] = []

    def __init__(self, api_key=None, model='echo', base_url=''):
        self.api_key = api_key or 'test-key'
        self.model = model
        self.base_url = base_url
        self.last_usage = {}

    async def generate_json(self, *, system, user, schema, task):
        payload = json.loads(user)
        blocks = payload.get("blocks") or []
        _EchoProvider.calls.append([block["block_id"] for block in blocks])
        self.last_usage = {"input_tokens": 10, "output_tokens": 5}
        return {"blocks": [{"block_id": block["block_id"], "content": block["content"]}
                           for block in blocks]}


def _run(instructor, source_id, **extra):
    body = {"source_document_id": source_id, "operation": "word_to_qmd"}
    body.update(extra)
    job = ok(instructor.write("/generation-jobs", body), allowed=(200, 202))
    return ok(instructor.get(f"/generation-jobs/{job['job_id']}"))


def test_only_the_selected_batch_is_sent_to_the_model(setup, monkeypatch):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    _two_batches(monkeypatch)
    monkeypatch.setattr(qmd_module, "OpenAIProvider", _EchoProvider)

    _EchoProvider.calls = []
    first = _run(instructor, source_id)
    assert first["status"] == "succeeded", first
    assert len(_EchoProvider.calls) == 2, "整段生成会转换两批"
    batch_one, batch_two = _EchoProvider.calls
    before = ok(instructor.get(f"/source-documents/{source_id}/qmd"))["qmd"]["blocks"]

    # 只重试第 2 批：模型只应看到第 2 批的块。
    _EchoProvider.calls = []
    retried = _run(instructor, source_id, retry_chunks=[2], expected_total_batches=2)
    assert retried["status"] == "succeeded", retried
    assert _EchoProvider.calls == [batch_two], "只有被选中的批次发往模型"

    # 关键性质：批次重试不得改变块序列——未被重试的批次原样保留，顺序不变。
    after = ok(instructor.get(f"/source-documents/{source_id}/qmd"))["qmd"]["blocks"]
    assert after == before


def test_retry_chunks_are_validated_against_the_current_batch_plan(setup, monkeypatch):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    _two_batches(monkeypatch)

    outside = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd", "retry_chunks": [5]})
    assert outside.status_code == 422
    assert outside.json()["code"] == "INVALID_RETRY_CHUNKS"
    assert outside.json()["details"]["total_batches"] == 2

    empty = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd", "retry_chunks": []})
    assert empty.status_code == 422
    assert empty.json()["code"] == "INVALID_RETRY_CHUNKS"

    # 批次划分变了就拒绝，避免按错位的批次号重试。
    stale = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "word_to_qmd",
        "retry_chunks": [1], "expected_total_batches": 7})
    assert stale.status_code == 409
    assert stale.json()["code"] == "BATCH_PLAN_CHANGED"

    wrong_operation = instructor.write("/generation-jobs", {
        "source_document_id": source_id, "operation": "qmd_to_resources", "retry_chunks": [1]})
    assert wrong_operation.status_code == 422
    assert wrong_operation.json()["code"] == "RETRY_NOT_APPLICABLE"


def test_a_plain_job_still_converts_every_batch(setup, monkeypatch):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id = _prepare(instructor)
    _two_batches(monkeypatch)
    monkeypatch.setattr(qmd_module, "OpenAIProvider", _EchoProvider)

    _EchoProvider.calls = []
    result = _run(instructor, source_id)
    assert result["status"] == "succeeded"
    assert len(_EchoProvider.calls) == 2, "不传 retry_chunks 时全部批次都转换"
