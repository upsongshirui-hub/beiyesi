"""把 OCR 结果并回教材（T1.1 闭环）。

**不联网、不花钱**：直接往队列目录写一份"已完成的识别结果"，验证并入的三条边界：
只追加、不覆盖、幂等；以及没有结果时给出可执行的下一步而不是静默成功。
"""
import json
from pathlib import Path

from app import ocr_queue

from test_qmd_api import uploaded, workflow  # noqa: F401  (pytest fixtures)


def _mark_scanned(workflow, source_id: str, digits=(2, 3)):
    store = workflow[0].state.qmd_store
    item = store.get(source_id)
    source = item["source"]
    summary = dict(getattr(source, "summary", None) or {})
    summary["ocr_required_pages"] = list(digits)
    if hasattr(source, "summary"):
        source.summary = summary
    else:  # pragma: no cover
        source["summary"] = summary
    store.persist(item)
    return item


def _write_result(workflow, item, pages=(2,)):
    settings = workflow[0].state.settings
    digest = ocr_queue.digest_of(Path(item["path"]).read_bytes())
    ocr_queue.write_result(digest, {"digest": digest, "pages": [
        {"page": page, "model": "qwen3-vl-32b-instruct", "blocks": [
            {"type": "title", "text": f"第 {page} 页的标题"},
            {"type": "text", "text": f"第 {page} 页的正文内容，来自扫描页识别。"},
            {"type": "text", "text": "   "},   # 空白块要被丢掉，不能污染课件
        ]} for page in pages]}, settings)
    return digest


def test_applying_ocr_appends_blocks_and_is_idempotent(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    item = _mark_scanned(workflow, source_id)
    before = len(list(getattr(item["source"], "blocks", []) or []))

    ready = client.post(f"/source-documents/{source_id}/ocr-queue/apply")
    assert ready.status_code == 409, "没有识别结果时不能假装成功"
    assert ready.json()["code"] == "OCR_RESULT_NOT_READY"

    _write_result(workflow, item)
    first = client.post(f"/source-documents/{source_id}/ocr-queue/apply").json()
    assert first["added_blocks"] == 2, first          # 标题 + 正文；空白块被丢掉
    assert first["total_blocks"] == before + 2
    assert first["pages"] == [2]
    assert "教师复核" in first["formula_note"]

    again = client.post(f"/source-documents/{source_id}/ocr-queue/apply").json()
    assert again["added_blocks"] == 0, "重复并入不能重复追加"
    assert again["total_blocks"] == before + 2


def test_applied_blocks_keep_a_traceable_anchor(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    item = _mark_scanned(workflow, source_id)
    _write_result(workflow, item, pages=(3,))
    client.post(f"/source-documents/{source_id}/ocr-queue/apply")
    store = workflow[0].state.qmd_store
    blocks = getattr(store.get(source_id)["source"], "blocks", [])
    appended = [block for block in blocks if str(getattr(block, "block_id", "")).startswith("ocr_")]
    assert appended, "并入的块要能被认出来"
    assert all(":page3:ocr" in block.source_anchor for block in appended), \
        [block.source_anchor for block in appended]
    assert all(block.text.strip() for block in appended), "空白块不该进课件"


def test_the_existing_content_is_never_overwritten(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    item = _mark_scanned(workflow, source_id)
    original = [getattr(block, "text", "") for block in getattr(item["source"], "blocks", [])]
    _write_result(workflow, item)
    client.post(f"/source-documents/{source_id}/ocr-queue/apply")
    store = workflow[0].state.qmd_store
    after = [getattr(block, "text", "") for block in getattr(store.get(source_id)["source"], "blocks", [])]
    assert after[:len(original)] == original, "并入只能是**追加**，不能改原有内容"
