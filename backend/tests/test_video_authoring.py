"""Independent teacher video requests, audio recovery and optional course attachment."""
import json
import asyncio
from copy import deepcopy
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app import teaching_video, video_authoring
from app.media_store import MediaStore
from app.qmd import QmdBlock
from test_m1 import ok, setup, teacher, student  # noqa: F401
from test_narration import FakeGPT, FakeTTS, course  # noqa: F401
from test_teaching_video import fake_renderer


class VideoGPT(FakeGPT):
    async def generate_json(self, **kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            return {"issues": []}
        return await super().generate_json(**kwargs)


def install(app, monkeypatch, tmp_path):
    app.state.narration_gpt = VideoGPT()
    app.state.narration_gpt.api_key = "fake"
    app.state.narration_tts = FakeTTS()
    app.state.media_store = MediaStore(tmp_path / "independent-media")
    monkeypatch.setattr(video_authoring, "capability", lambda: {"ready": True})
    calls = []
    fake_renderer(monkeypatch, calls)
    return calls


def test_teacher_can_produce_a_video_without_a_course_or_narration(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    calls = install(app, monkeypatch, tmp_path)
    brief = {"topic": "需求价格弹性", "requirements": "用咖啡店涨价讲解收入变化", "minutes": 2}
    created = ok(client.write("/teaching-video-jobs", brief), (202,))
    job = ok(client.get("/teaching-video-jobs/" + created["job_id"]))
    assert job["status"] == "succeeded" and job["source_document_id"] is None, {k: job.get(k) for k in ("status", "stage", "error_code", "error_message", "error_details")}
    assert job["result"]["has_audio"] and len(calls) == 1
    assert not ok(client.get("/source-documents"))["items"]
    assert client.http.get(job["result"]["url"]).status_code == 200
    assert app.state.narration_gpt.prompts[0][0] == "teaching_video_script"
    assert "咖啡店涨价" in app.state.narration_gpt.prompts[0][1]
    assert ok(client.get("/teaching-video-jobs"))["items"][0]["job_id"] == job["job_id"]
    dubbed = len(app.state.narration_tts.calls)
    reused = ok(client.write("/teaching-video-jobs", brief), (202,))
    assert reused["job_id"] == job["job_id"] and len(calls) == 1
    assert len(app.state.narration_tts.calls) == dubbed
    other, _ = teacher(admin, factory, name="other_video_teacher")
    assert other.http.get(job["result"]["url"]).status_code == 404
    assert not ok(other.get("/teaching-video-jobs"))["items"]


def test_video_background_work_does_not_lock_other_teacher_writes(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    other, _ = teacher(admin, factory, name="concurrent_video_teacher")
    install(app, monkeypatch, tmp_path)
    started, release = Event(), Event()

    async def blocked_production(request, store, job):
        started.set()
        await asyncio.to_thread(release.wait, 10)

    monkeypatch.setattr(video_authoring, "produce", blocked_production)
    with ThreadPoolExecutor(max_workers=2) as pool:
        creating = pool.submit(client.write, "/teaching-video-jobs", {"topic": "机会成本"})
        try:
            assert started.wait(5), "Video background task did not start"
            writing = pool.submit(other.write, "/classrooms", {"name": "视频制作期间创建班级"})
            response = writing.result(timeout=3)
            assert response.status_code == 200, response.text
        finally:
            release.set()
        assert creating.result(timeout=5).status_code == 202


@pytest.mark.parametrize("operation", ["narration", "course_video", "auto_narration", "voice", "dub", "rewrite", "wan"])
def test_course_media_background_work_releases_write_transaction(course, monkeypatch, operation):
    from app import narration
    from test_teaching_video import ready
    app, admin, factory, client, source = course
    source, narration_id = ready(course)
    other, _ = teacher(admin, factory, name="other_media_writer")
    started, release = Event(), Event()

    async def blocked_work(*args):
        started.set()
        await asyncio.to_thread(release.wait, 10)

    if operation in {"voice", "dub"}:
        monkeypatch.setattr(narration, "_dub_record", blocked_work)
        path, body = f"/narrations/{narration_id}/{operation}", ({"voice": "teacher", "speech_rate": 1.1} if operation == "voice" else {})
    elif operation == "rewrite":
        original = app.state.narration_gpt.generate_json
        async def slow_rewrite(**kwargs):
            await blocked_work()
            return await original(**kwargs)
        monkeypatch.setattr(app.state.narration_gpt, "generate_json", slow_rewrite)
        record = app.state.narration_store._items[narration_id]
        scene_id = record["scenes"][0]["id"]
        path, body = f"/narrations/{narration_id}/scenes/{scene_id}/rewrite", {"instruction": "简化例子"}
    elif operation == "wan":
        from app import video_api
        def slow_video(*args, **kwargs):
            started.set()
            release.wait(10)
            return {"digest": "fake", "url": "/test", "model": "fake-wan"}
        monkeypatch.setattr(video_api, "generate_video", slow_video)
        path, body = f"/source-documents/{source}/videos", {"prompt": "移动平均教学片段"}
    elif operation == "course_video":
        monkeypatch.setattr(teaching_video, "capability", lambda: {"ready": True})
        monkeypatch.setattr(teaching_video, "run_job", blocked_work)
        monkeypatch.setattr(video_authoring, "run_job", blocked_work)
        path, body = f"/source-documents/{source}/teaching-video-jobs", {"narration_id": narration_id}
    else:
        monkeypatch.setattr(narration, "_run_generation", blocked_work)
        if operation == "narration":
            section = ok(client.get(f"/source-documents/{source}/narration-sections"))["items"][0]["section_block_id"]
            path, body = f"/source-documents/{source}/narrations", {"section_block_ids": [section], "regenerate": True}
        else:
            detail = ok(client.get(f"/source-documents/{source}"))
            blocks = detail["qmd"]["blocks"]
            paragraph = next(b for b in blocks if b["block_type"] == "paragraph")
            paragraph["content"] += " 教师补充说明。"
            path, body = f"/chapters/{detail['chapter_id']}/revisions", {"blocks": blocks, "expected_head_revision_id": detail["head_revision_id"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        creating = pool.submit(client.write, path, body)
        try:
            assert started.wait(5), "Media background task did not start"
            writing = pool.submit(other.write, "/classrooms", {"name": "后台媒体制作期间继续操作"})
            response = writing.result(timeout=3)
            assert response.status_code == 200, response.text
        finally:
            release.set()
        assert creating.result(timeout=5).status_code in (200, 201, 202)


def test_video_attachment_is_optional_and_scoped_to_owned_course(course, monkeypatch, tmp_path):
    app, admin, factory, client, source = course
    install(app, monkeypatch, tmp_path)
    created = ok(client.write("/teaching-video-jobs", {"topic": "边际成本", "minutes": 1}), (202,))
    job = ok(client.get("/teaching-video-jobs/" + created["job_id"]))
    url = app.state.media_store.url(job["result"]["digest"], source)
    assert client.http.get(url).status_code == 404
    grant = ok(client.write(f"/teaching-video-jobs/{job['job_id']}/attach", {"source_document_id": source}))
    assert grant["result"]["url"] == url and client.http.get(url).status_code == 200
    other, _ = teacher(admin, factory, name="other_attach_teacher")
    assert other.write(f"/teaching-video-jobs/{job['job_id']}/attach", {"source_document_id": source}).status_code == 404


def test_failed_voice_retries_reuse_script_and_completed_sentences(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    calls = install(app, monkeypatch, tmp_path)
    original = app.state.narration_tts.synthesize
    async def fail(text, voice):
        if "卡片" in text:
            raise RuntimeError("语音暂时失败")
        return await original(text, voice)
    app.state.narration_tts.synthesize = fail
    brief = {"topic": "机会成本"}
    first = ok(client.write("/teaching-video-jobs", brief), (202,))
    job = ok(client.get("/teaching-video-jobs/" + first["job_id"]))
    assert job["status"] == "failed" and not calls
    assert len(app.state.narration_gpt.prompts) == 1
    app.state.narration_tts.synthesize = original
    ok(client.write("/teaching-video-jobs", brief), (202,))
    done = ok(client.get("/teaching-video-jobs/" + first["job_id"]))
    assert done["status"] == "succeeded" and len(app.state.narration_gpt.prompts) == 1
    assert app.state.narration_tts.calls.count("先看一个问题。") == 1
    assert app.state.narration_tts.calls.count("再看这张卡片。") == 1


def test_foreign_reference_is_rejected_before_spending(course, monkeypatch, tmp_path):
    app, admin, factory, client, source = course
    calls = install(app, monkeypatch, tmp_path)
    other, _ = teacher(admin, factory, name="other_reference_teacher")
    response = other.write("/teaching-video-jobs", {"topic": "边际效用", "reference_source_id": source})
    assert response.status_code == 404 and not calls and not app.state.narration_gpt.prompts
    assert client.write("/teaching-video-jobs", {"topic": "   "}).status_code == 422


def test_overlong_script_is_repaired_before_speech_is_purchased():
    provider = VideoGPT()
    original = provider.generate_json
    tasks = []
    async def generated(**kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            return await original(**kwargs)
        tasks.append(kwargs["task"])
        result = await original(**kwargs)
        if len(tasks) == 1:
            result = deepcopy(result)
            for scene in result["scenes"]:
                for sentence in scene["sentences"]:
                    sentence["speak"] = sentence["caption"] = "这是解释机会成本的一个教学假设例子。" * 6
        else:
            assert "旁白总字数" in kwargs["user"]
        return result
    provider.generate_json = generated
    scenes = asyncio.run(video_authoring.script(provider, {"topic": "机会成本", "minutes": 1}, None))
    assert tasks == ["teaching_video_script", "teaching_video_script_repair"]
    assert sum(len(s["speak"]) for scene in scenes for s in scene["sentences"]) <= 280


def test_content_errors_are_repaired_before_dubbing(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    calls = install(app, monkeypatch, tmp_path)
    original = app.state.narration_gpt.generate_json
    reviews = []
    async def review(**kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            reviews.append(kwargs["user"])
            assert not app.state.narration_tts.calls
            return {"issues": ["formula：弹性分类须明确取绝对值"] if len(reviews) == 1 else []}
        if kwargs["task"] == "teaching_video_script_repair":
            assert "绝对值" in kwargs["user"] and "上一版完整场景" in kwargs["user"]
        return await original(**kwargs)
    app.state.narration_gpt.generate_json = review
    created = ok(client.write("/teaching-video-jobs", {"topic": "需求价格弹性"}), (202,))
    job = ok(client.get("/teaching-video-jobs/" + created["job_id"]))
    assert job["status"] == "succeeded" and len(reviews) == 2 and len(calls) == 1


def test_unresolved_content_errors_stop_before_dubbing(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    calls = install(app, monkeypatch, tmp_path)
    original = app.state.narration_gpt.generate_json
    async def reject(**kwargs):
        if kwargs["task"] == "teaching_video_content_review":
            return {"issues": ["formula：定义与分类矛盾"]}
        return await original(**kwargs)
    app.state.narration_gpt.generate_json = reject
    created = ok(client.write("/teaching-video-jobs", {"topic": "需求价格弹性"}), (202,))
    job = ok(client.get("/teaching-video-jobs/" + created["job_id"]))
    assert job["status"] == "failed" and not app.state.narration_tts.calls and not calls


@pytest.mark.parametrize("attached,included", [(True, True), (False, True), (True, False)])
def test_student_can_read_only_an_attached_video_in_the_published_snapshot(course, monkeypatch, tmp_path, attached, included):
    app, admin, factory, client, source = course
    install(app, monkeypatch, tmp_path)
    created = ok(client.write("/teaching-video-jobs", {"topic": "需求价格弹性"}), (202,))
    job = ok(client.get("/teaching-video-jobs/" + created["job_id"]))
    digest = job["result"]["digest"]
    if attached:
        ok(client.write(f"/teaching-video-jobs/{job['job_id']}/attach", {"source_document_id": source}))
    if included:
        item = app.state.qmd_store.get(source)
        block = QmdBlock(block_id="teacher:demand_video", block_type="video", origin="teacher",
                         source_anchor=item["qmd"].blocks[0].source_anchor,
                         content={"media_digest": digest, "caption": "独立教学视频"})
        app.state.qmd_store.put_qmd(source, item["qmd"].model_copy(update={"blocks": item["qmd"].blocks + [block]}),
                                    item["head_revision_id"])
    pupil, _ = student(admin, factory, number="video_pupil", name="视频学生")
    outsider, _ = student(admin, factory, number="video_outsider", name="未入班学生")
    classroom = ok(client.write("/classrooms", {"name": "视频测试班", "term": "2026"}))
    ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}))
    published = ok(client.write(f"/source-documents/{source}/publish", {"public": False, "classroom_ids": [classroom["id"]]}))
    url = f"/api/v1/courses/{published['course_id']}/media/{digest}?scene=banji:{classroom['id']}&version={published['version']}"
    response = pupil.http.get(url, headers={"Range": "bytes=0-3"})
    assert response.status_code == (206 if attached and included else 404), response.text
    if attached and included:
        assert response.content == b"test"
    assert outsider.http.get(url).status_code == 404
    assert pupil.http.get(job["result"]["url"]).status_code == 403
    ok(client.write(f"/teacher/published-courses/{published['course_id']}/withdraw", {}))
    assert pupil.http.get(url).status_code == 404
