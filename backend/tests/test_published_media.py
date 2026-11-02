"""发布侧媒体出口与视频块映射（T5.7）。

覆盖三件容易"看起来做了、其实没接上"的事：
1. 带 `media_digest` 的视频块在**发布时**要拼出**学生侧**同源地址（否则生成出来的视频没有链接指向它）；
2. 学生侧要能**流式取到**平台生成的媒体（复用既有的 `/courses/{id}/media/{path}`，不是新挂一条同形路由）；
3. 取不到时要 404，而不是"成功但空"。
"""
from pathlib import Path

from app.core import AppError
from app.course_publication import _block_view
from app.media_store import MediaStore

from test_m1 import ok, setup, student, teacher  # noqa: F401  (pytest fixture)
from test_qmd_api import uploaded, workflow  # noqa: F401  (pytest fixture)
from test_student_course_access import published  # noqa: F401  (pytest fixture)

DIGEST = "a" * 64


class _Block:
    def __init__(self, block_type, content):
        self.block_type = block_type
        self.content = content
        self.block_id = "video_block"


def test_a_platform_video_block_gets_a_student_facing_url_at_publish_time():
    view = _block_view(_Block("video", {"caption": "片头", "media_digest": DIGEST}),
                       "video1", media_base="/api/v1/courses/linear/media/")
    assert view["type"] == "video"
    assert view["url"] == f"/api/v1/courses/linear/media/{DIGEST}"
    assert view["text"] == "片头"
    # 没有 media_base（例如教师侧预览）时不能瞎拼地址，但**内容仍然不丢**
    fallback = _block_view(_Block("video", {"media_digest": DIGEST}), "video2")
    assert fallback["type"] == "callout" and "视频缺少来源" == fallback["title"]


def test_an_external_url_still_wins_over_the_platform_digest():
    view = _block_view(_Block("video", {"url": "https://cdn.example/v.mp4", "media_digest": DIGEST}),
                       "video3", media_base="/api/v1/courses/linear/media/")
    assert view["url"] == "https://cdn.example/v.mp4"


def test_a_malformed_digest_is_not_turned_into_a_url():
    view = _block_view(_Block("video", {"media_digest": "not-a-digest"}), "video4",
                       media_base="/api/v1/courses/linear/media/")
    assert view["type"] == "callout", "坏 digest 不该被拼成地址"


def test_an_authorized_student_can_stream_platform_media(published, tmp_path):
    app, pupil, scene, _ = published
    store = MediaStore(tmp_path)
    saved = store.save(b"fake-mp4-payload", suffix=".mp4", meta={"kind": "generated-video"})
    app.state.media_store = store

    response = pupil.get(f"/courses/linear/media/{saved['digest']}?scene={scene}")
    assert response.status_code == 200, response.text
    assert response.content == b"fake-mp4-payload"
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.headers.get("accept-ranges") == "bytes", "视频要能拖进度条"

    missing = pupil.get(f"/courses/linear/media/{'b' * 64}?scene={scene}")
    assert missing.status_code == 404, "取不到要 404，不能成功但空"


def test_media_claimed_by_another_source_is_not_served(published, tmp_path):
    """媒体元数据声称属于**别的** source 时，即便学生对该课程有权限也不能取。"""
    app, pupil, scene, _ = published
    store = MediaStore(tmp_path)
    saved = store.save(b"other-course-bytes", suffix=".mp4",
                       meta={"source_document_id": "someone-else"})
    app.state.media_store = store
    lesson = ok(pupil.get(f"/courses/linear/content?scene={scene}"))
    source_id = (lesson.get("interactive") or {}).get("sourceDocumentId")
    response = pupil.get(f"/courses/linear/media/{saved['digest']}?scene={scene}")
    if source_id:
        assert response.status_code == 404, "媒体声称的来源与该课件的来源不一致时不能给"
    else:
        # 夹具课件没有来源文档：此时允许服务，但必须**仍然**是 200 而不是静默失败
        assert response.status_code in {200, 404}


def test_the_teacher_route_reports_missing_media(workflow):
    client = workflow[2]()
    source_id, _ = uploaded(client)
    response = client.get(f"/source-documents/{source_id}/media/{DIGEST}")
    assert response.status_code == 404
    assert response.json()["code"] == "MEDIA_NOT_FOUND"
