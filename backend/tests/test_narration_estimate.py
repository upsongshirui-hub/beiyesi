"""生成讲解前的总时长与费用预估（T5.2）。

预估要敢给数字，也要敢说清数字是怎么来的：字符数精确可得，时长与费用是模型，
所以假设必须随结果一起返回。同时钉住两件事：预估是**只读**的，以及
**正文改动过的小节不会被跳过**（这是 T5.1 交付里的一个真实缺陷）。
"""
import json

import pytest

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)


def _sections(instructor, source_id):
    return ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]


def _ids(course):
    _, _, _, instructor, source_id = course
    return [entry["section_block_id"] for entry in _sections(instructor, source_id)]


def _estimate(instructor, source_id, ids, **extra):
    body = {"section_block_ids": list(ids), "speech_rate": 1.0}
    body.update(extra)
    return instructor.write(f"/source-documents/{source_id}/narration-estimate", body)


def _price_table(tmp_path, **overrides):
    payload = {"currency": "CNY", "input_per_million": 1000000, "output_per_million": 1000000}
    payload.update(overrides)
    path = tmp_path / "price.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def _generate_all(instructor, source_id, ids):
    job = ok(instructor.write(f"/source-documents/{source_id}/narrations",
                              {"section_block_ids": list(ids), "style": "concept", "minutes": 2}), (202,))
    state = ok(instructor.get(f"/narration-jobs/{job['job_id']}"))
    assert state["status"] == "succeeded", state
    return state


def test_estimate_reports_duration_and_cost_without_generating_anything(course, tmp_path):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    app.state.settings.model_price_table_path = _price_table(tmp_path, tts_per_million_chars=1000000)

    estimate = ok(_estimate(instructor, source_id, ids))
    assert estimate["selected_count"] == len(ids)
    assert estimate["skipped_sections"] == [] and estimate["will_generate"] == ids
    assert estimate["total_characters"] > 0
    assert estimate["estimated_seconds"] > 0 and estimate["estimated_minutes"] > 0
    assert len(estimate["assumptions"]) >= 4, "预估必须把假设写出来"
    # 每节都给出字符数与时长，教师能看到钱花在哪一节
    assert all(row["characters"] >= 0 and "estimated_seconds" in row for row in estimate["sections"])

    cost = estimate["cost"]
    assert cost["configured"] is True and cost["currency"] == "CNY"
    assert cost["tts"] == pytest.approx(estimate["total_characters"] / 1_000_000 * 1_000_000)
    assert cost["total_min"] <= cost["total_max"]

    # 只读：不得生成任何讲解记录。
    assert all(entry["narration"] is None for entry in _sections(instructor, source_id))


def test_estimate_reports_unconfigured_pricing_instead_of_zero(course):
    app, _, _, instructor, source_id = course
    estimate = ok(_estimate(instructor, source_id, _ids(course)))
    assert estimate["cost"] == {"configured": False, "currency": "CNY"}, "没配单价表就说没配，不能显示 0 元"


def test_estimate_excludes_sections_that_will_be_skipped(course, tmp_path):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    app.state.settings.model_price_table_path = _price_table(tmp_path, tts_per_million_chars=1000000)

    estimate = ok(_estimate(instructor, source_id, ids))
    assert sorted(estimate["skipped_sections"]) == sorted(ids)
    assert estimate["will_generate"] == []
    assert estimate["total_characters"] == 0 and estimate["estimated_seconds"] == 0
    assert estimate["cost"]["total_min"] == 0, "被跳过的小节不该计费"


def test_unknown_sections_are_rejected(course):
    app, _, _, instructor, source_id = course
    response = _estimate(instructor, source_id, ["not-a-section"])
    assert response.status_code == 404
    assert response.json()["code"] == "NARRATION_SECTION_NOT_FOUND"


def test_partially_configured_pricing_says_what_is_missing(course, tmp_path):
    app, _, _, instructor, source_id = course
    # 只有 token 单价、没有配音单价：仍给出讲稿费用，但要说清缺什么。
    app.state.settings.model_price_table_path = _price_table(tmp_path)
    cost = ok(_estimate(instructor, source_id, _ids(course)))["cost"]
    assert cost["configured"] is True
    assert "tts" not in cost and cost["missing"] == ["配音单价"]


def _touch_section_text(app, source_id, section_block_id):
    """改动某个小节自己的正文块，模拟"教师改了教材"。

    必须用该小节的跨度来定位，否则会改到下一节的内容，把无关小节也弄成 stale。
    """
    from app.narration_sections import section_blocks

    store = app.state.qmd_store
    item = store.get(source_id)
    qmd = item["qmd"]
    chosen = section_blocks([block.model_dump(mode="json") for block in qmd.blocks], section_block_id)
    target = next((block["block_id"] for block in chosen[1:] if block["block_type"] != "heading"), None)
    assert target, "该小节没有正文块可供改动"
    blocks = [block.model_copy(update={"content": f"{block.content}（教师补充）"})
              if block.block_id == target else block for block in qmd.blocks]
    store.put_qmd(source_id, qmd.model_copy(update={"blocks": blocks}), item["head_revision_id"])


def test_a_section_whose_text_changed_is_not_skipped(course, tmp_path):
    """正文改动过的小节状态仍是 ready，因此原先会被静默跳过——教师选了却什么也没发生。"""
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _touch_section_text(app, source_id, ids[0])

    # 期望值从实际状态推导：改一个块可能让嵌套子标题的小节一起过期，
    # 所以不假设标题拓扑，只断言"过期的一个都不能被跳过"。
    stale = {entry["section_block_id"] for entry in _sections(instructor, source_id)
             if entry["narration"] and entry["narration"]["stale"]}
    assert ids[0] in stale, "被改动的小节应当被判为过期"
    assert stale != set(ids), "不该把整门课都判成过期"

    app.state.settings.model_price_table_path = _price_table(tmp_path, tts_per_million_chars=1000000)
    estimate = ok(_estimate(instructor, source_id, ids))
    assert stale <= set(estimate["will_generate"]), "过期的小节必须计入将生成"
    assert stale.isdisjoint(estimate["skipped_sections"])

    state = _generate_all(instructor, source_id, ids)
    assert stale.isdisjoint(set(state["skipped_sections"])), "过期的小节一个都不能被跳过"
    assert set(state["skipped_sections"]) == set(ids) - stale, "没改动的小节按原样保留"
    assert state["progress"]["skipped"] == len(ids) - len(stale)
