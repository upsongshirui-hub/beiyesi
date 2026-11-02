"""发布前的讲解播放清单（T5.6）。

核心要求：**预览所见 = 发布所得**。所以这里刻意复用发布会用的 `_narration_records`，
并且钉住三件事：只有已确认的会进清单、按小节顺序、正文改动过的要标出来。
"""
from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)
from test_narration_estimate import _generate_all, _ids, _sections, _touch_section_text


def _playback(instructor, source_id):
    return instructor.get(f"/source-documents/{source_id}/narration-playback")


def _confirm_all(instructor, source_id):
    narrative_ids = [entry["narration"]["narration_id"] for entry in _sections(instructor, source_id)
                     if entry["narration"]]
    ok(instructor.write(f"/source-documents/{source_id}/narrations/confirm-batch",
                        {"narration_ids": narrative_ids}))


def test_unconfirmed_narrations_are_not_previewed(course):
    """教师还没确认的讲解不该出现在"学生视角"里——预览要和发布一致。"""
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)

    listing = ok(_playback(instructor, source_id))
    assert listing["count"] == 0 and listing["narrations"] == [], "刚生成完（待确认）时预览里没有讲解"

    _confirm_all(instructor, source_id)
    listing = ok(_playback(instructor, source_id))
    assert listing["count"] == len(ids)
    assert listing["audio_base"].endswith(f"/source-documents/{source_id}/narration-audio/")


def test_the_playlist_follows_section_order_and_carries_scenes(course):
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _confirm_all(instructor, source_id)

    listing = ok(_playback(instructor, source_id))
    assert [row["section_block_id"] for row in listing["narrations"]] == ids, "按小节顺序播放"
    assert all(row["scenes"] for row in listing["narrations"]), "必须带上讲稿场景，否则前端没法播"
    assert all(row["narration_id"] and row["section_title"] for row in listing["narrations"])
    assert all(row["duration_ms"] >= 0 for row in listing["narrations"])
    assert listing["stale_count"] == 0


def test_a_confirmed_narration_whose_text_changed_is_flagged(course):
    """正文改动过的已确认讲解仍会随发布上线，但播出来与页面对不上，必须提前标记。"""
    app, _, _, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _confirm_all(instructor, source_id)
    _touch_section_text(app, source_id, ids[0])

    listing = ok(_playback(instructor, source_id))
    stale = {row["section_block_id"] for row in listing["narrations"] if row["stale"]}
    assert ids[0] in stale, "被改动的小节必须标出来"
    assert listing["stale_count"] == len(stale) >= 1
    assert len(listing["narrations"]) == len(ids), "过期的讲解仍会在清单里（它确实会发布）"


def test_the_playlist_is_owner_scoped(course):
    app, admin, factory, instructor, source_id = course
    ids = _ids(course)
    _generate_all(instructor, source_id, ids)
    _confirm_all(instructor, source_id)

    other, _ = teacher(admin, factory, "teacher_b")
    assert _playback(other, source_id).status_code == 404
