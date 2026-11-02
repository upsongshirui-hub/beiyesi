"""发布前检查项的可执行阻断（T6.2）。

关键：**不是无解锁的硬阻断**。`teacher_changes.requires_review` 一旦置位就永远不会
自动清除（教师编辑正文或资源都会置位），而编辑正是正常工作流——硬阻断会让改过内容
的教师**永久无法发布**。所以做成"默认拒绝 + 逐项确认后放行"，确认记入审计：
它仍是一道真门禁，而不是界面上的一句提示。
"""
from app.course_publication import review_blockers

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)


def _publish(instructor, source_id, **extra):
    body = {"public": True}
    body.update(extra)
    return instructor.write(f"/source-documents/{source_id}/publish", body)


def _edit_a_block(instructor, source_id):
    before = ok(instructor.get(f"/source-documents/{source_id}"))
    blocks = [dict(block) for block in before["blocks"]]
    blocks[0]["content"] = f"{blocks[0].get('content', '')}（教师补充）"
    return ok(instructor.write(f"/chapters/{before['chapter_id']}/revisions",
                               {"blocks": blocks, "expected_head_revision_id": before["revision_id"]}))


def test_a_clean_course_publishes_without_any_acknowledgement(course):
    """别把门禁做成过度阻断：没有待复核事项时不该多问一句。"""
    app, _, _, instructor, source_id = course
    assert ok(_publish(instructor, source_id))["status"] == "published"


def test_publishing_is_blocked_until_review_items_are_acknowledged(course):
    app, _, _, instructor, source_id = course
    _edit_a_block(instructor, source_id)

    blocked = _publish(instructor, source_id)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "REVIEW_REQUIRED"
    blockers = blocked.json()["details"]["blockers"]
    assert [item["id"] for item in blockers] == ["teacher_changes"]
    assert "正文" in blockers[0]["detail"]

    # 逐项确认后放行；确认本身不是无痕的。
    assert ok(_publish(instructor, source_id,
                       acknowledged_review_items=["teacher_changes"]))["status"] == "published"


def test_acknowledging_something_else_does_not_open_the_gate(course):
    """确认一个无关项不能顺带放行——否则阻断形同虚设。"""
    app, _, _, instructor, source_id = course
    _edit_a_block(instructor, source_id)
    response = _publish(instructor, source_id, acknowledged_review_items=["not_a_blocker"])
    assert response.status_code == 409
    assert [item["id"] for item in response.json()["details"]["blockers"]] == ["teacher_changes"]


def test_the_gate_is_visible_before_the_teacher_clicks_publish(course):
    """点发布前就要能看到门槛，否则教师只会撞上一个 409。"""
    app, _, _, instructor, source_id = course
    assert ok(instructor.get(f"/source-documents/{source_id}/publication"))["review_blockers"] == []
    _edit_a_block(instructor, source_id)
    listing = ok(instructor.get(f"/source-documents/{source_id}/publication"))
    assert [item["id"] for item in listing["review_blockers"]] == ["teacher_changes"]
    assert listing["publication"] is None, "未发布时也必须能看到阻断项"


def test_review_blockers_are_computed_from_the_evidence():
    assert review_blockers({}) == []
    assert review_blockers({"resources": None}) == []

    teacher = review_blockers({"resources": {"generation_evidence": {"teacher_changes": {
        "requires_review": True, "qmd_changed": True, "resource_ids": ["a", "b"]}}}})
    assert [item["id"] for item in teacher] == ["teacher_changes"]
    assert "正文" in teacher[0]["detail"] and "2 项课程资源" in teacher[0]["detail"]

    draft = review_blockers({"resources": {"generation_evidence": {
        "review_draft": {"requires_review": True}}}})
    assert [item["id"] for item in draft] == ["review_draft"]

    revise = review_blockers({"resources": {"generation_evidence": {
        "final_review_report": {"verdict": "revise"}}}})
    assert [item["id"] for item in revise] == ["final_review_revise"]

    # 草稿与终审同时存在时只报一次：同一件事不该被列两遍。
    both = review_blockers({"resources": {"generation_evidence": {
        "review_draft": {}, "final_review_report": {"verdict": "reject"}}}})
    assert [item["id"] for item in both] == ["review_draft"]
