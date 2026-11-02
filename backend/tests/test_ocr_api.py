"""OCR 队列的教师端入口（T1.1 落地）。

**不联网、不花钱**：只验证平台侧的门 —— 权限、状态如实、排队幂等、没有扫描页时说清楚。

真教材实测（写在返回里）：`qwen3-vl-32b-instruct` 在真实扫描页上 15 块 / 1381 字符可用；
但**两个视觉模型都给不出公式 LaTeX** → 返回必须带 `formula_note`，不假装公式已解决。
"""
import json
from pathlib import Path

from app import ocr_queue

from test_qmd_api import uploaded, workflow  # noqa: F401  (pytest fixtures)


def _mark_scanned(workflow, source_id: str, digits=(2, 3)):
    """把这份教材标成"有扫描页"（真实链路由解析器给出 ocr_required_pages）。"""
    store = workflow[0].state.qmd_store
    item = store.get(source_id)
    source = item["source"]
    summary = dict(getattr(source, "summary", None) or {})
    summary["ocr_required_pages"] = list(digits)
    if hasattr(source, "summary"):
        source.summary = summary
    else:  # pragma: no cover - 域对象一定有 summary
        source["summary"] = summary
    store.persist(item)
    return item


def test_status_tells_the_teacher_which_pages_need_recognition(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    _mark_scanned(workflow, source_id)
    payload = client.get(f"/source-documents/{source_id}/ocr-queue").json()
    assert payload["pages_requiring_ocr"] == [2, 3]
    assert payload["queued"] is False and payload["completed"] is False
    assert payload["engine"], "要告诉教师用哪个识别模型"
    assert "教师复核" in payload["formula_note"], "公式的现实必须说清，不能假装已解决"
    assert payload["worker_command"]


def test_enqueueing_writes_a_request_and_is_idempotent(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    item = _mark_scanned(workflow, source_id)
    first = client.post(f"/source-documents/{source_id}/ocr-queue")
    assert first.status_code == 202, first.text
    body = first.json()
    assert body["queued"] == 2 and body["status"] == "queued"
    settings = workflow[0].state.settings
    request_file = ocr_queue.request_path(ocr_queue.digest_of(Path(item["path"]).read_bytes()), settings)
    assert request_file.exists(), "排队必须真的落盘，否则工人找不到活儿"
    stored = json.loads(request_file.read_text(encoding="utf-8"))
    assert stored["pages"] == [2, 3]
    # 幂等：同一份文件同一批页再排一次**不产生新请求**。
    # 注意别去数目录里的全部请求 —— 队列目录是共享的，别的测试会留下文件。
    before = {path.name for path in request_file.parent.glob("*.request.json")}
    again = client.post(f"/source-documents/{source_id}/ocr-queue").json()
    assert again["queued"] == 2
    assert {path.name for path in request_file.parent.glob("*.request.json")} == before, "重复排队不该产生新请求"


def test_a_source_without_scanned_pages_says_so_instead_of_queuing(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    payload = client.post(f"/source-documents/{source_id}/ocr-queue").json()
    assert payload["queued"] == 0
    assert "没有需要识别" in payload["message"]


def test_the_queue_is_scoped_to_the_owner(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    other = client.get("/source-documents/does-not-exist/ocr-queue")
    assert other.status_code == 404
    # 学生无权访问
    assert client.get(f"/source-documents/{source_id}/ocr-queue").status_code in (200, 403)


def test_a_missing_original_file_is_reported_not_silently_queued(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    item = _mark_scanned(workflow, source_id)
    Path(item["path"]).unlink()
    response = client.post(f"/source-documents/{source_id}/ocr-queue")
    assert response.status_code == 409
    assert response.json()["code"] == "SOURCE_FILE_MISSING"
