"""视频的教师端接口（T5.7 落地）。

**不联网、不花钱**：`video.generate_video` 被替换成预制结果，验证的是平台侧的门：
权限、素材拼提示词、媒体层入库、以及失败时的错误码。
"""
import json

import pytest

from app.core import AppError
from app.media_store import MediaStore
from app import video, video_api

from test_qmd_api import uploaded, workflow  # noqa: F401  (pytest fixtures)


def _fake_generate(monkeypatch, captured: dict):
    def runner(prompt, *, media_store, source_document_id, size=None, settings=None):
        captured.update({"prompt": prompt, "source_document_id": source_document_id, "size": size})
        # 真的往媒体层写一份，验证"返回的地址确实能取到东西"
        saved = media_store.save(b"fake-mp4", suffix=".mp4",
                                 meta={"source_document_id": source_document_id})
        return {"digest": saved["digest"], "bytes": saved["bytes"], "media_type": "video/mp4",
                "url": media_store.url(saved["digest"], source_document_id), "reused": False,
                "model": "wanx2.1-t2v-turbo", "task_id": "t1", "elapsed_ms": 1234}
    monkeypatch.setattr("app.video_api.generate_video", runner)


def test_the_capability_endpoint_tells_the_teacher_what_it_costs(workflow):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    payload = client.get(f"/source-documents/{source_id}/video-capability").json()
    assert payload["async_and_paid"] is True, "点之前就要知道它会收费、且是异步的"
    assert "按需触发" in payload["trigger_hint"]
    assert payload["model"], "要告诉教师会用哪个模型"


def test_creating_a_video_returns_a_usable_same_origin_url(workflow, monkeypatch):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    captured: dict = {}
    _fake_generate(monkeypatch, captured)

    response = client.post(f"/source-documents/{source_id}/videos", {"prompt": "片头：时间序列与移动平均"})
    assert response.status_code in (200, 201), response.text
    payload = response.json()
    assert payload["digest"] and payload["media_type"] == "video/mp4"
    assert payload["url"].startswith(f"/api/v1/source-documents/{source_id}/media/")
    assert captured["source_document_id"] == source_id
    assert captured["prompt"] == "片头：时间序列与移动平均"

    # 地址**真的指向媒体层里已有的文件**（教师端媒体路由另有专门用例）
    store = workflow[0].state.media_store
    path, media_type = store.resolve(payload["digest"])
    assert path.is_file() and path.read_bytes() == b"fake-mp4"
    assert media_type == "video/mp4"
    streamed = client.http.get(payload["url"])
    assert streamed.status_code == 200 and streamed.content == b"fake-mp4"
    partial = client.http.get(payload["url"], headers={"Range": "bytes=0-3"})
    assert partial.status_code == 206 and partial.content == b"fake"
    another_source, _ = uploaded(client)
    assert client.get(f"/source-documents/{another_source}/media/{payload['digest']}").status_code == 404
    other = workflow[2]("teacher_b")
    assert other.http.get(payload["url"]).status_code == 404


def test_without_a_prompt_the_platform_composes_a_teaching_intro(workflow, monkeypatch):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)
    captured: dict = {}
    _fake_generate(monkeypatch, captured)
    client.post(f"/source-documents/{source_id}/videos", {})
    prompt = captured["prompt"]
    assert "教学片头" in prompt and len(prompt) <= 1200
    assert "避免堆砌文字" in prompt, "提示词要克制，不要把正文堆进去"


def test_video_uses_the_saved_course_and_selected_section(workflow, monkeypatch):
    from test_qmd_api import confirm
    client = workflow[2]()
    source_id, source = uploaded(client)
    confirm(client, source_id, source)
    item = workflow[0].state.qmd_store.get(source_id)
    workflow[0].state.qmd_store.put_qmd(source_id, item["confirmed_qmd"], item["head_revision_id"])
    section = next(block for block in item["qmd"].blocks
                   if block.block_type == "heading" and "移动平均" in str(block.content))
    captured = {}
    _fake_generate(monkeypatch, captured)
    response = client.post(f"/source-documents/{source_id}/videos",
                           {"section_block_id": section.block_id})
    assert response.status_code == 200, response.text
    assert "第6章 时间序列预测" in captured["prompt"]
    assert "移动平均" in captured["prompt"]


def test_generation_failures_are_reported_with_a_code(workflow, monkeypatch):  # noqa: F811
    client = workflow[2]()
    source_id, _ = uploaded(client)

    def boom(*args, **kwargs):
        raise AppError(503, "VIDEO_FAILED", "视频任务失败", {"reason": "provider said no"})

    monkeypatch.setattr("app.video_api.generate_video", boom)
    response = client.post(f"/source-documents/{source_id}/videos", {"prompt": "x"})
    assert response.status_code == 503
    assert response.json()["code"] == "VIDEO_FAILED"


def test_an_unknown_source_is_rejected_before_any_generation(workflow, monkeypatch):  # noqa: F811
    """来源不存在时要在**调模型之前**就 404（别把付费调用花在无效请求上）。"""
    client = workflow[2]()
    monkeypatch.setattr("app.video_api.generate_video",
                        lambda *a, **k: pytest.fail("不该走到生成这一步"))
    assert client.post("/source-documents/src_not_mine/videos", {"prompt": "x"}).status_code == 404
    assert client.get("/source-documents/src_not_mine/video-capability").status_code == 404
