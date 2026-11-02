"""正文变更后的自动重做、影响面与账本（T5.4）。

决策依据 §2.7 D1（自动重做，已确认）与 §2.8 E3（只告警不封顶，因此必须有事后可见的账本）。
三条最要紧的：
1. 只有**本次真正改动的小节**才重做——否则每次保存都会把历史遗留的过期小节再烧一遍钱。
2. 保存**绝不能**因为讲解记账出问题而失败。
3. 关掉自动重做时，影响面仍要如实报告（只是不排期）。
"""
from copy import deepcopy

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)
from test_narration_estimate import _generate_all, _ids, _sections


def _confirm_all(client, source_id):
    """先把整章确认为 ready，这样"没动过的讲解必须保持已确认"才有意义。"""
    narration_ids = [entry["narration"]["narration_id"] for entry in _sections(client, source_id)
                     if entry["narration"]]
    result = ok(client.write(f"/source-documents/{source_id}/narrations/confirm-batch",
                             {"narration_ids": narration_ids}))
    assert result["confirmed_count"] == len(narration_ids), result


def _edit_heading(client, source_id, section_block_id, suffix="（教师改了标题）"):
    """改动某个小节**标题**的内容：标题只属于它自己的跨度，影响面精确可控。"""
    before = ok(client.get(f"/source-documents/{source_id}"))
    blocks = deepcopy(before["blocks"])
    for block in blocks:
        if block.get("block_id") == section_block_id:
            block["content"] = f"{block.get('content', '')}{suffix}"
            break
    else:
        raise AssertionError("找不到该小节的标题块")
    saved = ok(client.write(f"/chapters/{before['chapter_id']}/revisions",
                            {"blocks": blocks, "expected_head_revision_id": before["revision_id"]}))
    return before, saved


def _affected_ids(saved):
    return sorted(row["section_block_id"] for row in saved["narration_impact"]["affected"])


def test_editing_the_body_rebuilds_only_the_affected_narrations(course):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    assert len(ids) >= 2, "样例应有多个小节"
    _generate_all(instructor, source_id, ids)
    _confirm_all(instructor, source_id)

    _, saved = _edit_heading(instructor, source_id, ids[0])
    impact = saved["narration_impact"]
    assert impact["auto_redo"] is True, "默认就是自动重做（已确认的行为）"
    assert _affected_ids(saved) == [ids[0]], "只重做本次真正改动的小节"
    assert len(impact["scheduled_job_ids"]) == 1

    # 重做完成后该小节不再是过期状态：新讲稿对应新正文。
    entry = next(item for item in _sections(instructor, source_id)
                 if item["section_block_id"] == ids[0])
    assert entry["narration"]["stale"] is False, "重做后不应再是过期状态"
    assert entry["narration"]["status"] != "ready", "重做后要回到待教师确认"
    # 没动过的讲解必须保持"已确认"，不能被重做顺手重新打开。
    untouched = next(item for item in _sections(instructor, source_id)
                     if item["section_block_id"] == ids[1])
    assert untouched["narration"]["status"] == "ready"

    events = ok(instructor.get("/narration-auto-redo"))["events"]
    assert len(events) == 1
    assert events[0]["section_block_ids"] == [ids[0]]
    assert events[0]["auto_redo"] is True and events[0]["scheduled_jobs"]


def test_saving_without_changing_the_body_does_not_regenerate_anything(course):
    """每次保存都重做一遍是最贵的错误：没有实际改动就不能排期。"""
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)

    before = ok(instructor.get(f"/source-documents/{source_id}"))
    saved = ok(instructor.write(f"/chapters/{before['chapter_id']}/revisions",
                                {"blocks": deepcopy(before["blocks"]),
                                 "expected_head_revision_id": before["revision_id"]}))
    impact = saved["narration_impact"]
    assert impact["affected"] == [], "正文没变就不该有受影响的小节"
    assert impact["scheduled_job_ids"] == [], "更不该花钱重做"
    assert ok(instructor.get("/narration-auto-redo"))["events"] == [], "没有受影响就不记一笔"


def test_attaching_section_video_keeps_confirmed_narration_and_does_not_regenerate(course):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _confirm_all(instructor, source_id)
    prompts_before = len(app.state.narration_gpt.prompts)
    tts_before = len(app.state.narration_tts.calls)
    before = ok(instructor.get(f"/source-documents/{source_id}"))
    blocks = deepcopy(before["blocks"])
    index = next(index for index, block in enumerate(blocks) if block["block_id"] == ids[0])
    blocks.insert(index + 1, {"block_id": "teacher-section-video", "block_type": "video",
                              "content": {"url": "https://example.com/rendered-section.mp4", "caption": "本节讲解视频"}})
    saved = ok(instructor.write(f"/chapters/{before['chapter_id']}/revisions", {
        "blocks": blocks, "expected_head_revision_id": before["revision_id"]}))
    assert saved["narration_impact"]["affected"] == []
    assert saved["narration_impact"]["scheduled_job_ids"] == []
    assert len(app.state.narration_gpt.prompts) == prompts_before
    assert len(app.state.narration_tts.calls) == tts_before
    assert all(entry["narration"]["status"] == "ready" and not entry["narration"]["stale"]
               for entry in _sections(instructor, source_id))
    # A subsequent semantic change still invalidates and rebuilds this section.
    _, changed = _edit_heading(instructor, source_id, ids[0])
    assert _affected_ids(changed) == [ids[0]]
    assert len(changed["narration_impact"]["scheduled_job_ids"]) == 1


def test_turning_auto_redo_off_still_reports_the_impact(course):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    assert ok(instructor.put("/narration-preferences", {"auto_redo": False}))["auto_redo"] is False

    _, saved = _edit_heading(instructor, source_id, ids[0])
    impact = saved["narration_impact"]
    assert impact["auto_redo"] is False
    assert impact["scheduled_job_ids"] == [], "关掉之后不排期"
    assert _affected_ids(saved) == [ids[0]], "但影响面必须如实报告"
    assert "关闭自动重做" in impact["reason"]

    entry = next(item for item in _sections(instructor, source_id)
                 if item["section_block_id"] == ids[0])
    assert entry["narration"]["stale"] is True, "没重做就还是过期状态"
    assert ok(instructor.get("/narration-auto-redo"))["events"][0]["auto_redo"] is False


def test_the_ledger_is_scoped_to_the_teacher_and_shows_this_month(course):
    app, admin, factory, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _edit_heading(instructor, source_id, ids[0])

    ledger = ok(instructor.get("/narration-auto-redo"))
    assert ledger["this_month"]["events"] == 1
    assert ledger["this_month"]["sections"] == 1
    assert ledger["warning"] is None, "未配置阈值就只报合计、不告警"

    other, _ = teacher(admin, factory, "teacher_b")
    theirs = ok(other.get("/narration-auto-redo"))
    assert theirs["events"] == [] and theirs["this_month"]["events"] == 0, "账本按教师隔离"


def test_a_configured_threshold_warns_without_limiting(course):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    app.state.settings.narration_auto_redo_monthly_warning = 1

    _edit_heading(instructor, source_id, ids[0], "（第一次改）")
    _edit_heading(instructor, source_id, ids[0], "（第二次改）")

    ledger = ok(instructor.get("/narration-auto-redo"))
    assert ledger["this_month"]["events"] == 2
    warning = ledger["warning"]
    assert warning and warning["threshold"] == 1 and warning["count"] == 2
    assert "不限制" in warning["message"], "告警必须说清它不限制任何用量"
    # 告警不阻断：后续保存照样成功。
    _edit_heading(instructor, source_id, ids[0], "（第三次改）")


def test_auto_redo_keeps_the_original_style_and_voice(course):
    """自动重做必须沿用教师原来选的风格与音色，不能悄悄改回默认值。"""
    app, _, _, instructor, source_id = course
    listing = ok(instructor.get(f"/source-documents/{source_id}/narration-sections"))["items"]
    section = listing[0]["section_block_id"]
    job = ok(instructor.write(f"/source-documents/{source_id}/narrations",
                              {"section_block_ids": [section], "style": "review", "minutes": 5,
                               "voice": "teacher", "speech_rate": 1.15}), (202,))
    assert ok(instructor.get(f"/narration-jobs/{job['job_id']}"))["status"] == "succeeded"

    _, saved = _edit_heading(instructor, source_id, section)
    assert _affected_ids(saved) == [section]
    entry = next(item for item in _sections(instructor, source_id)
                 if item["section_block_id"] == section)
    assert entry["narration"]["voice"]["speech_rate"] == 1.15, "语速沿用原设置"
    assert entry["narration"]["status"] != "ready"
