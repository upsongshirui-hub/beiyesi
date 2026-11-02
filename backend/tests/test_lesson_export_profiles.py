"""两种导出分开（T6.4 / §2.9 F3）。

旧实现只有一个导出：内嵌了 `narration-player.js` 却**没有任何讲解数据**，
离线包既没有讲解、也不会报错。现在两种版本各自成立：
- 学生版：带讲解与互动，并**如实标注联网依赖**；
- 教师存档版：轻量、不含音频与播放器，但保留讲稿文本。
"""
from test_m1 import ok, setup, teacher  # noqa: F401  (pytest fixture)
from test_narration import course  # noqa: F401  (pytest fixture)
from test_narration_estimate import _generate_all, _ids, _sections


def _export(client, source_id, profile: str | None = None):
    url = f"/source-documents/{source_id}/export-html"
    if profile is not None:
        url += f"?profile={profile}"
    return client.get(url)


def _confirm_all(instructor, source_id):
    narration_ids = [entry["narration"]["narration_id"] for entry in _sections(instructor, source_id)
                     if entry["narration"]]
    ok(instructor.write(f"/source-documents/{source_id}/narrations/confirm-batch",
                        {"narration_ids": narration_ids}))


def _page(client, source_id, profile=None):
    response = _export(client, source_id, profile)
    assert response.status_code == 200, response.text
    return response.text


def test_the_student_edition_carries_narration_and_labels_connectivity(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    _confirm_all(instructor, source_id)

    page = _page(instructor, source_id, "student")
    assert "讲解音频需要联网播放" in page, "联网依赖必须如实标注，而不是假装完全离线"
    assert "function renderNarrationPlayer" in page, "学生版必须真的带讲解播放器"
    assert "先看一个问题。" in page, "讲解数据要真的在导出里"
    assert f"/source-documents/{source_id}/narration-audio/" in page, "音频地址指向平台"
    assert "互动演示、公式与讲稿字幕可离线查看" in page, "说清哪些不需要联网"


def test_the_archive_edition_is_lightweight_and_keeps_the_script(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))
    _confirm_all(instructor, source_id)

    page = _page(instructor, source_id, "archive")
    assert "教师存档版" in page
    assert "function renderNarrationPlayer" not in page, "存档版不加载讲解播放器"
    assert '"narrations"' not in page, "存档版不带讲解音频数据"
    assert "讲解音频需要联网播放" not in page, "存档版不该出现学生版的联网提示"
    assert "智慧讲解脚本（存档）" in page, "但讲稿文本要留下，存档不能丢内容"
    assert "先看一个问题。" in page


def test_the_default_export_is_the_archive_profile(course):
    """不明说就不往离线包里塞播放器——这正是旧实现的缺陷所在。"""
    app, _, _, instructor, source_id = course
    page = _page(instructor, source_id)
    assert "function renderNarrationPlayer" not in page
    assert "教师存档版" in page


def test_unconfirmed_narrations_are_not_exported(course):
    app, _, _, instructor, source_id = course
    _generate_all(instructor, source_id, _ids(course))  # 仅生成，尚未确认
    page = _page(instructor, source_id, "student")
    assert '"narrations":' in page and "先看一个问题。" not in page, \
        "未确认的讲解不随导出——与发布会发出去的内容保持一致"


def test_an_unknown_profile_is_refused(course):
    app, _, _, instructor, source_id = course
    response = _export(instructor, source_id, "whatever")
    assert response.status_code == 422
    assert response.json()["code"] == "UNKNOWN_EXPORT_PROFILE"
    assert response.json()["details"]["profiles"] == ["student", "archive"]
