"""发布历史与回滚（T6.3）。

`published_release` 表早就由迁移建好了（带 `restored_from`），但**从未接线**。
本轮把它接上。回滚语义由既有的表结构决定：版本号按 (课程, 版本) 唯一，
学生进度也按版本隔离，所以回滚**不能复活旧版本号**——它产出内容等于历史版本的
**新版本**，并用 `restored_from` 记住来源。
"""
from copy import deepcopy

from sqlalchemy import select

from app.models import PublishedRelease

from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)


def _publish(instructor, source_id, **extra):
    body = {"public": True}
    body.update(extra)
    return instructor.write(f"/source-documents/{source_id}/publish", body)


def _edit(instructor, source_id):
    before = ok(instructor.get(f"/source-documents/{source_id}"))
    blocks = [dict(block) for block in before["blocks"]]
    blocks[0]["content"] = f"{blocks[0].get('content', '')}（第二版）"
    ok(instructor.write(f"/chapters/{before['chapter_id']}/revisions",
                        {"blocks": blocks, "expected_head_revision_id": before["revision_id"]}))


def _content(lesson):
    value = deepcopy(lesson)
    value.pop("version", None)
    (value.get("course") or {}).pop("revision", None)
    return value


def _releases(app):
    with app.state.session_factory() as db:
        return {row.version: row for row in db.scalars(select(PublishedRelease))}


def test_publishing_archives_every_version(course):
    app, _, _, instructor, source_id = course
    first = ok(_publish(instructor, source_id))
    _edit(instructor, source_id)
    second = ok(_publish(instructor, source_id, acknowledged_review_items=["teacher_changes"]))
    assert first["version"] != second["version"]

    rows = _releases(app)
    assert set(rows) == {first["version"], second["version"]}, "每一版都要留档"
    assert rows[second["version"]].restored_from is None, "正常发布不是回滚"


def test_a_teacher_can_roll_back_to_an_earlier_version(course):
    app, _, _, instructor, source_id = course
    version_a = ok(_publish(instructor, source_id))["version"]
    _edit(instructor, source_id)
    version_b = ok(_publish(instructor, source_id,
                            acknowledged_review_items=["teacher_changes"]))["version"]

    listing = ok(instructor.get(f"/source-documents/{source_id}/publication/versions"))
    assert [item["version"] for item in listing["items"]] == [version_b, version_a], "最新在前"
    assert listing["current_version"] == version_b
    assert [item["current"] for item in listing["items"]] == [True, False]

    rolled = ok(instructor.write(f"/source-documents/{source_id}/publication/rollback",
                                 {"version": version_a}))
    assert rolled["version"] not in {version_a, version_b}, "回滚产出新版本号，不复活旧版本"
    assert rolled["status"] == "published"

    rows = _releases(app)
    assert _content(rows[rolled["version"]].lesson_json) == _content(rows[version_a].lesson_json), \
        "回滚后的内容必须等于被选中的历史版本"
    assert rows[rolled["version"]].restored_from == version_a, "历史要能看出它来自哪一版"

    listing = ok(instructor.get(f"/source-documents/{source_id}/publication/versions"))
    assert listing["current_version"] == rolled["version"]
    assert {version_a, version_b} <= {item["version"] for item in listing["items"]}, "历史不被回滚抹掉"
    restored = next(item for item in listing["items"] if item["version"] == rolled["version"])
    assert restored["restored_from"] == version_a and restored["current"] is True


def test_rolling_back_to_the_current_version_is_refused(course):
    app, _, _, instructor, source_id = course
    version = ok(_publish(instructor, source_id))["version"]
    response = instructor.write(f"/source-documents/{source_id}/publication/rollback",
                                {"version": version})
    assert response.status_code == 409
    assert response.json()["code"] == "ALREADY_CURRENT"


def test_an_unknown_version_cannot_be_rolled_back(course):
    app, _, _, instructor, source_id = course
    ok(_publish(instructor, source_id))
    response = instructor.write(f"/source-documents/{source_id}/publication/rollback",
                                {"version": "pub_not_a_real_version"})
    assert response.status_code == 404
    assert response.json()["code"] == "RELEASE_NOT_FOUND"


def test_the_history_is_scoped_to_its_owner(course):
    app, admin, factory, instructor, source_id = course
    ok(_publish(instructor, source_id))
    other, _ = teacher(admin, factory, "teacher_b")
    assert other.get(f"/source-documents/{source_id}/publication/versions").status_code == 404
    assert other.write(f"/source-documents/{source_id}/publication/rollback",
                       {"version": "pub_x"}).status_code == 404
