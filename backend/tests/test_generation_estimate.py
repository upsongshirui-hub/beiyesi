"""确认目录前的成本预估（T2.4）。

预估必须在"尚未确认"的状态下就能算出来，而且不能冻结范围、不能建任务、不能调用模型——
否则它就从"先看代价"变成了"已经买了"。
"""
import json

from test_m1 import ok, setup, teacher
from test_qmd_api import sample_docx


def _upload(instructor):
    uploaded = ok(instructor.write("/source-documents/uploads", files={"file": (
        "chapter6.docx", sample_docx(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )}))
    return uploaded["source_document_id"], uploaded["parse_result"]["chapters"]


def _estimate(instructor, source_id, **body):
    return instructor.write(f"/source-documents/{source_id}/generation-estimate", body)


def test_estimate_reports_scope_without_freezing_or_creating_a_job(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, chapters = _upload(instructor)
    store = app.state.qmd_store

    estimate = ok(_estimate(instructor, source_id,
                            chapter_ids=[item["id"] for item in chapters],
                            include_full_text=True))
    scope = estimate["scope"]
    assert scope["include_full_text"] is True
    assert scope["selected_block_count"] > 0
    assert scope["total_batches"] >= 1
    assert scope["input_chars"] > 0
    assert scope["text_block_count"] + scope["preserved_block_count"] == scope["selected_block_count"]

    plan = estimate["estimate"]
    assert plan["model_calls"]["min"] < plan["model_calls"]["max"]
    assert plan["tokens"]["input"][0] < plan["tokens"]["input"][1]
    assert plan["tokens"]["output"][0] < plan["tokens"]["output"][1]
    # 假设必须写出来，否则区间数字无法被质疑或校正。
    assert len(plan["assumptions"]) >= 4
    # 未配置单价表时明确说没有，而不是给一个假的 0 元。
    assert plan["cost"] == {"configured": False}

    # 关键契约：预估过后仍然是"未确认"，也没有产生任务或调用任何模型。
    item = store.get(source_id)
    assert item.get("confirmation") is None
    assert item.get("confirmed_qmd") is None
    assert list(store.storage_dir.glob("job_*.json")) == []


def test_section_scope_is_narrower_than_full_text(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, chapters = _upload(instructor)

    full = ok(_estimate(instructor, source_id, chapter_ids=[item["id"] for item in chapters],
                        include_full_text=True))
    section = ok(_estimate(instructor, source_id, chapter_ids=[chapters[0]["id"]],
                           include_full_text=False))

    assert section["scope"]["include_full_text"] is False
    assert section["scope"]["selected_titles"]
    assert section["scope"]["selected_block_count"] <= full["scope"]["selected_block_count"]
    assert section["estimate"]["tokens"]["input"][1] <= full["estimate"]["tokens"]["input"][1]


def test_invalid_or_empty_selection_is_rejected(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, chapters = _upload(instructor)

    unknown = _estimate(instructor, source_id, chapter_ids=["no_such_node"], include_full_text=True)
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "INVALID_DIRECTORY_SELECTION"

    empty = _estimate(instructor, source_id, chapter_ids=[], include_full_text=False)
    assert empty.status_code == 422
    assert empty.json()["code"] == "EMPTY_DIRECTORY_SELECTION"


def test_configured_price_table_produces_a_currency_range(setup, tmp_path):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, chapters = _upload(instructor)
    body = {"chapter_ids": [item["id"] for item in chapters], "include_full_text": True}

    table = tmp_path / "price.json"
    table.write_text(json.dumps({"currency": "CNY", "input_per_million": 4,
                                 "output_per_million": 16}), encoding="utf-8")
    app.state.settings.model_price_table_path = str(table)

    cost = ok(_estimate(instructor, source_id, **body))["estimate"]["cost"]
    assert cost["configured"] is True
    assert cost["currency"] == "CNY"
    assert 0 < cost["min"] <= cost["max"]

    # 单价翻倍，区间上限必须随之上升。
    table.write_text(json.dumps({"currency": "CNY", "input_per_million": 8,
                                 "output_per_million": 32}), encoding="utf-8")
    doubled = ok(_estimate(instructor, source_id, **body))["estimate"]["cost"]
    assert doubled["max"] > cost["max"]


def test_broken_price_table_fails_closed(setup, tmp_path):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    source_id, chapters = _upload(instructor)
    body = {"chapter_ids": [item["id"] for item in chapters], "include_full_text": True}

    table = tmp_path / "price.json"
    table.write_text('{"input_per_million": 4}', encoding="utf-8")
    app.state.settings.model_price_table_path = str(table)
    missing_rate = _estimate(instructor, source_id, **body)
    assert missing_rate.status_code == 500
    assert missing_rate.json()["code"] == "PRICE_TABLE_INVALID"

    table.write_text("{not json", encoding="utf-8")
    assert _estimate(instructor, source_id, **body).status_code == 500
