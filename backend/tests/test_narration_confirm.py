"""整章确认（T5.3）。

要点：**刻意不做全有或全无**——整章里有一节还没配音就整章失败，教师只能一条条试，
那正是"整章确认"要解决的问题。所以部分成功 + 逐条原因才是对的。
另外：正文改动过的讲解即使已确认过也要拦下，否则会把对不上正文的音频发出去。
"""
from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)
from test_narration_estimate import _generate_all, _ids, _sections, _touch_section_text


def _narration_ids(instructor, source_id):
    return [entry["narration"]["narration_id"] for entry in _sections(instructor, source_id)
            if entry["narration"]]


def _confirm(instructor, source_id, narration_ids):
    return instructor.write(f"/source-documents/{source_id}/narrations/confirm-batch",
                            {"narration_ids": list(narration_ids)})


def test_a_whole_chapter_can_be_confirmed_in_one_request(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    narration_ids = _narration_ids(instructor, source_id)
    assert len(narration_ids) >= 2, "样例应产生多个讲解"

    result = ok(_confirm(instructor, source_id, narration_ids))
    assert sorted(result["confirmed"]) == sorted(narration_ids)
    assert result["blocked"] == [] and result["confirmed_count"] == len(narration_ids)
    assert all(entry["narration"]["status"] == "ready" for entry in _sections(instructor, source_id))


def test_one_undubbed_section_does_not_block_the_rest(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    narration_ids = _narration_ids(instructor, source_id)
    victim = narration_ids[0]

    # 抹掉某一节的配音引用，模拟"这一节还没配音"。
    store = app.state.narration_store
    record = store._items[victim]
    record["scenes"][0]["sentences"][0]["audio_hash"] = None
    store.save(record)

    result = ok(_confirm(instructor, source_id, narration_ids))
    assert result["confirmed_count"] == len(narration_ids) - 1, "其余小节仍应确认成功"
    assert victim not in result["confirmed"]
    blocked = {item["narration_id"]: item for item in result["blocked"]}
    assert blocked[victim]["reason"] == "NOT_DUBBED" and "配音" in blocked[victim]["message"]
    statuses = {entry["narration"]["narration_id"]: entry["narration"]["status"]
                for entry in _sections(instructor, source_id)}
    assert statuses[victim] != "ready" and all(
        statuses[nid] == "ready" for nid in result["confirmed"])


def test_a_narration_whose_text_changed_cannot_be_confirmed(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    _touch_section_text(app, source_id, _ids(course)[0])

    stale = {entry["narration"]["narration_id"] for entry in _sections(instructor, source_id)
             if entry["narration"] and entry["narration"]["stale"]}
    assert stale, "教材改动后应有讲解被判为过期"
    narration_ids = _narration_ids(instructor, source_id)
    assert stale != set(narration_ids), "不该整门课都过期"

    result = ok(_confirm(instructor, source_id, narration_ids))
    assert set(result["confirmed"]) == set(narration_ids) - stale
    reasons = {item["narration_id"]: item["reason"] for item in result["blocked"]}
    assert set(reasons) == stale and set(reasons.values()) == {"STALE"}

    # 过期的讲解不能被"确认"洗白。
    statuses = {entry["narration"]["narration_id"]: entry["narration"]["status"]
                for entry in _sections(instructor, source_id)}
    assert all(statuses[nid] != "ready" for nid in stale)


def test_unknown_identifiers_are_reported_instead_of_failing_the_batch(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    narration_ids = _narration_ids(instructor, source_id)

    result = ok(_confirm(instructor, source_id, ["nar_missing", narration_ids[0]]))
    assert result["confirmed"] == [narration_ids[0]]
    assert result["blocked"] == [{"narration_id": "nar_missing", "reason": "NOT_FOUND",
                                  "message": "讲解不存在或不属于当前教师"}]


def test_confirming_an_already_confirmed_narration_is_idempotent(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    narration_ids = _narration_ids(instructor, source_id)
    ok(_confirm(instructor, source_id, narration_ids))
    again = ok(_confirm(instructor, source_id, narration_ids))
    assert again["confirmed_count"] == len(narration_ids)
    assert again["blocked"] == []
