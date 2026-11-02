"""视频制作 v2：任务状态机、事件、渲染器清单/清理的单测。

运行：
    .venv\\Scripts\\python.exe -m pytest tests/test_video_pipeline.py -q
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))


@pytest.fixture()
def workdir(request):
    """沙箱里系统临时目录不可写，用仓库内 artifacts/pytest-tmp 代替。"""
    path = REPO / "artifacts" / "pytest-tmp" / request.node.name
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)

from app import teaching_video_render as renderer  # noqa: E402
from app import video_pipeline as vp  # noqa: E402


class FakeStore:
    def __init__(self, directory: Path):
        self.directory = directory


# ------------------------------------------------------------------ job 结构

def test_build_job_has_v2_fields_and_nodes():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    assert job["schema_version"] == 2
    assert job["status"] == "queued"
    assert [node["name"] for node in job["nodes"]] == ["prepare_manifest", "render", "verify", "publish"]
    assert job["trace_id"].startswith("tr_")
    created = datetime.fromisoformat(job["created_at"])
    deadline = datetime.fromisoformat(job["deadline_at"])
    assert 40 * 60 <= (deadline - created).total_seconds() <= 50 * 60
    assert job["cancel_requested"] is False
    assert job["event_seq"] == 0
    assert job["versions"]["flow"] == "video-pipeline-v2"


def test_node_transitions_and_durations():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    vp.begin_node(job, "render")
    assert job["status"] == "running"
    assert vp.node(job, "render")["attempts"] == 1
    assert vp.active_node_name(job) == "render"
    vp.set_node_progress(job, "render", 3, 10)
    assert job["progress"]["done"] == 3 and job["progress"]["node"] == "render"
    vp.finish_node(job, "render", artifact={"segments": 10})
    item = vp.node(job, "render")
    assert item["status"] == "succeeded" and item["artifact"]["segments"] == 10
    assert item["duration_ms"] is not None
    assert vp.active_node_name(job) is None


def test_fail_node_records_kind_and_error():
    job = vp.build_job(job_id="vjob_x", kind="on-demand", tenant_id="t1", owner_id="u1")
    vp.begin_node(job, "render")
    vp.fail_node(job, "render", "MCP_CALL_TIMEOUT", "工具调用超时", kind="retryable")
    assert job["error_code"] == "MCP_CALL_TIMEOUT"
    assert job["error_kind"] == "retryable"
    assert vp.node(job, "render")["status"] == "failed"


def test_stop_reason_cancel_and_timeout():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    assert vp.stop_reason(job) is None
    job["cancel_requested"] = True
    assert vp.stop_reason(job) == "cancelled"
    job["cancel_requested"] = False
    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    job["deadline_at"] = past.isoformat()
    assert vp.stop_reason(job) == "timeout"
    assert vp.remaining_seconds(job) == 0.0


def test_can_retry_and_reset_keeps_completed_nodes():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    vp.begin_node(job, "render")
    vp.fail_node(job, "render", "MCP_CALL_TIMEOUT", "超时", kind="retryable")
    vp.finish_node(job, "prepare_manifest")
    job["status"] = "failed"
    job["error_code"] = "MCP_CALL_TIMEOUT"
    assert vp.can_retry(job) is True
    vp.reset_for_retry(job)
    assert job["status"] == "queued"
    assert job["error_code"] is None and job["error_kind"] is None
    assert job["retry_count"] == 1
    assert vp.node(job, "prepare_manifest")["status"] == "succeeded"   # 已完成的保留
    assert vp.node(job, "render")["status"] == "pending"               # 失败的回到待执行
    assert job["cancel_requested"] is False


def test_can_retry_rejects_input_errors():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    job.update(status="failed", error_code="VIDEO_NARRATION_NOT_READY")
    assert vp.can_retry(job) is False


def test_error_kind_mapping():
    assert vp.error_kind_for("MCP_CALL_TIMEOUT") == "retryable"
    assert vp.error_kind_for("VIDEO_RENDER_TIMEOUT") == "retryable"
    assert vp.error_kind_for("REMOTE_STATE_UNKNOWN") == "needs_manual"
    assert vp.error_kind_for("ARTIFACT_INVALID") == "needs_manual"
    assert vp.error_kind_for("VIDEO_NARRATION_STALE") == "permanent"
    assert vp.error_kind_for("SOMETHING", "请求超时，请稍后重试") == "retryable"
    assert vp.error_kind_for("WHATEVER", "参数错误") == "permanent"


def test_upgrade_v1_job_to_v2():
    old = {"job_id": "vjob_old", "kind": "on-demand", "status": "succeeded",
           "created_at": vp.iso(), "result": {"digest": "x"}}
    upgraded = vp.upgrade(old)
    assert upgraded["schema_version"] == 2
    assert [node["name"] for node in upgraded["nodes"]] == [
        "script", "tts", "render", "verify", "publish"]
    assert all(node["status"] == "succeeded" for node in upgraded["nodes"])
    assert upgraded["trace_id"].startswith("tr_")
    assert upgraded["deadline_at"]


def test_mark_worker_restarted_keeps_recoverable():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    vp.begin_node(job, "render")
    vp.mark_worker_restarted(job)
    assert job["status"] == "failed"
    assert job["error_code"] == "WORKER_RESTARTED"
    assert job["error_kind"] == "retryable"
    assert vp.node(job, "render")["status"] == "pending"


# ------------------------------------------------------------------ 事件与视图

def test_events_are_append_only_with_seq(workdir):
    store = FakeStore(workdir)
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    vp.append_event(store, job, "stage_changed", node_name="render", message="开始")
    vp.append_event(store, job, "progress", node_name="render", data={"done": 1})
    first = vp.read_events(store, "vjob_x")
    assert [event["seq"] for event in first] == [1, 2]
    assert first[0]["type"] == "stage_changed"
    assert vp.read_events(store, "vjob_x", after=1) == [first[1]]
    assert job["event_seq"] == 2


def test_public_view_has_nodes_and_summary():
    job = vp.build_job(job_id="vjob_x", kind="lesson_video", tenant_id="t1", owner_id="u1")
    vp.finish_node(job, "prepare_manifest")
    view = vp.public_view(job)
    assert view["schema_version"] == 2
    assert view["node_summary"]["total"] == 4
    assert view["node_summary"]["done"] == 1
    assert view["nodes"][0]["status"] == "succeeded"
    assert view["progress"]["nodes_total"] == 4


# ------------------------------------------------------------------ 渲染器清单

def _manifest(workdir: Path, audio_dir: str = "audio", *, extra: dict | None = None) -> dict:
    audio = workdir / "audio"
    audio.mkdir(exist_ok=True)
    digest = "a" * 64
    (audio / f"{digest}.mp3").write_bytes(b"fake")
    manifest = {"schema_version": 2, "size": "1280*720", "audio_dir": audio_dir,
                "narration": {"scenes": [{"id": "s1", "sentences": [
                    {"speak": "句子一", "caption": "句子一", "audio_hash": digest}]}]},
                "images": {}}
    if extra:
        manifest.update(extra)
    return manifest


def test_relative_audio_dir_resolution(workdir, monkeypatch):
    monkeypatch.setattr(renderer, "probe", lambda path: {"format": {"duration": "1.0"},
                                                         "streams": [{"codec_type": "audio"}]})
    manifest = _manifest(workdir)
    resolved = renderer.resolve_audio_dir(manifest, workdir)
    assert resolved == (workdir / "audio").resolve()
    slots = renderer._slots(manifest, workdir)
    assert len(slots) == 1 and slots[0][3] == 1.0


def test_missing_audio_hash_rejected(workdir, monkeypatch):
    monkeypatch.setattr(renderer, "probe", lambda path: {"format": {"duration": "1.0"},
                                                         "streams": [{"codec_type": "audio"}]})
    manifest = _manifest(workdir)
    manifest["narration"]["scenes"][0]["sentences"][0]["audio_hash"] = ""
    with pytest.raises(renderer.RenderError, match="缺少配音"):
        renderer._slots(manifest, workdir)


def test_missing_audio_dir_rejected(workdir):
    manifest = {"audio_dir": "", "narration": {"scenes": []}}
    with pytest.raises(renderer.RenderError, match="音频目录"):
        renderer.resolve_audio_dir(manifest, workdir)


def test_render_options_from_manifest():
    options = renderer.RenderOptions.from_manifest(
        {"options": {"browser": "C:/x/msedge.exe", "keep_frames": True, "max_duration_seconds": 30}})
    assert options.browser_executable == "C:/x/msedge.exe"
    assert options.keep_frames is True
    assert options.max_duration_seconds == 30


def test_remove_outputs_only_targets_segments(workdir):
    target = workdir / "teaching-video.mp4"
    completed = workdir / "render-result.json"
    target.write_bytes(b"x")
    completed.write_text("{}", encoding="utf-8")
    for index in range(3):
        (workdir / f"segment-{index:04d}.mp4").write_bytes(b"x")
    renderer._remove_outputs(workdir, target, completed, only=[1], force=False)
    assert not (workdir / "segment-0001.mp4").exists()
    assert (workdir / "segment-0000.mp4").exists()
    assert not target.exists() and not completed.exists()


def test_cleanup_assets_removes_frames_and_parts(workdir):
    (workdir / "frame-0000.png").write_bytes(b"x")
    (workdir / "segment-0000.part.mp4").write_bytes(b"x")
    renderer._cleanup_assets(workdir, keep_frames=False)
    assert not list(workdir.glob("frame-*.png"))
    assert not list(workdir.glob("*.part.mp4"))


def test_capability_detail_fields():
    detail = renderer.capability_detail()
    for key in ("ffmpeg", "ffprobe", "playwright", "browser", "font", "ready"):
        assert key in detail


def test_font_asset_resolves_existing_asset():
    assert renderer.font_asset().startswith("/assets/fonts/")


# ------------------------------------------------------------------ 任务仓库

def test_video_jobs_upgrades_and_marks_restart(workdir):
    from app.teaching_video import VideoJobs
    folder = workdir / "vjob_old"
    folder.mkdir(parents=True)
    legacy = {"job_id": "vjob_old", "kind": "lesson_video", "status": "running",
              "owner_id": "u1", "tenant_id": "t1", "created_at": vp.iso()}
    (folder / "job.json").write_text(json.dumps(legacy), encoding="utf-8")
    store = VideoJobs(workdir)
    job = store.items["vjob_old"]
    assert job["schema_version"] == 2
    assert job["status"] == "failed"
    assert job["error_code"] == "WORKER_RESTARTED"
    assert job["error_kind"] == "retryable"


def test_video_jobs_find_idempotent(workdir):
    from app.teaching_video import VideoJobs
    store = VideoJobs(workdir)
    job = vp.build_job(job_id="vjob_a", kind="lesson_video", tenant_id="t1", owner_id="u1",
                       idempotency_key="key-1")
    store.save(job)
    assert store.find_idempotent("key-1")["job_id"] == "vjob_a"
    assert store.find_idempotent("missing") is None
    job["status"] = "failed"
    assert store.find_idempotent("key-1") is None


# ------------------------------------------------------------------ 前置检查

def _valid_narration():
    return {"scenes": [{"id": "s1", "title": "测试", "layout": "statement",
                        "elements": [{"id": "el1", "kind": "text", "text": "内容"}],
                        "sentences": [{"id": "a", "speak": "这是一句完整的朗读文本", "caption": "这是一句完整的朗读文本",
                                       "actions": [{"type": "highlight", "element_id": "el1"}]}]}]}


def test_preflight_accepts_valid_narration():
    assert vp.preflight_narration(_valid_narration()) == []


def test_preflight_flags_missing_element_id_and_caption():
    narration = _valid_narration()
    narration["scenes"][0]["sentences"][0]["actions"] = [{"type": "zoom"}]
    narration["scenes"][0]["sentences"][0]["caption"] = ""
    issues = vp.preflight_narration(narration)
    assert any("zoom" in issue and "element_id" in issue for issue in issues)
    assert any("字幕" in issue for issue in issues)


def test_preflight_flags_duplicate_sentences():
    narration = _valid_narration()
    sentence = narration["scenes"][0]["sentences"][0]
    narration["scenes"][0]["sentences"].append({**sentence, "id": "b"})
    issues = vp.preflight_narration(narration)
    assert any("重复" in issue for issue in issues)


# ------------------------------------------------------------------ 远程视频 job

class _FakeMediaStore:
    def __init__(self):
        self.saved = []

    def save(self, data, *, suffix, meta):
        self.saved.append({"suffix": suffix, "meta": meta, "bytes": len(data)})
        return {"digest": "d" * 64, "bytes": len(data), "reused": False}

    def url(self, digest, source_id):
        return f"/api/v1/remote-video-jobs/x/media?d={digest}"


def _remote_job(store, workdir, *, task_id=None, cancel=False):
    job = vp.build_job(job_id="vjob_remote", kind="remote_video", tenant_id="t1", owner_id="u1",
                       source_document_id="src", prompt="演示视频", size=None, model=None,
                       request={},
                       remote={"request_key": "k" * 40, "provider": "bailian", "task_id": task_id,
                               "journal": None})
    if task_id:
        vp.begin_node(job, "submit")
        vp.finish_node(job, "submit", artifact={"task_id": task_id})
    if cancel:
        job["cancel_requested"] = True
    store.save(job)
    return job


def test_remote_job_submit_poll_download_publish(workdir, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import remote_video

    calls = []

    def fake_call(server, tool, args, timeout=0):
        calls.append(tool)
        if tool == "generate_video":
            assert args["wait"] is False
            return {"task_id": "task-1", "task_status": "PENDING"}
        return {"task_id": "task-1", "task_status": "SUCCEEDED", "video_url": "https://x/v.mp4"}

    monkeypatch.setattr(remote_video, "call_tool", fake_call)
    monkeypatch.setattr(remote_video, "_download", lambda url: b"video-bytes")
    monkeypatch.setattr(remote_video, "DEFAULT_POLL_SECONDS", 0)
    from app.teaching_video import VideoJobs
    store = VideoJobs(workdir / "jobs")
    job = _remote_job(store, workdir)
    media = _FakeMediaStore()
    app = SimpleNamespace(state=SimpleNamespace(media_store=media, settings=None))
    asyncio.run(remote_video.run_job(store, job, app))
    assert job["status"] == "succeeded"
    assert job["remote"]["task_id"] == "task-1"
    assert calls == ["generate_video", "video_status"]
    assert media.saved and media.saved[0]["suffix"] == ".mp4"
    assert job["result"]["url"].startswith("/api/v1/remote-video-jobs")
    statuses = {node["name"]: node["status"] for node in job["nodes"]}
    assert statuses["submit"] == "succeeded"
    assert statuses["poll"] == "succeeded"
    assert statuses["publish"] == "succeeded"


def test_remote_job_resume_never_resubmits(workdir, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import remote_video

    calls = []

    def fake_call(server, tool, args, timeout=0):
        calls.append(tool)
        return {"task_id": "task-1", "task_status": "SUCCEEDED", "video_url": "https://x/v.mp4"}

    monkeypatch.setattr(remote_video, "call_tool", fake_call)
    monkeypatch.setattr(remote_video, "_download", lambda url: b"video")
    monkeypatch.setattr(remote_video, "DEFAULT_POLL_SECONDS", 0)
    from app.teaching_video import VideoJobs
    store = VideoJobs(workdir / "jobs")
    job = _remote_job(store, workdir, task_id="task-1")
    app = SimpleNamespace(state=SimpleNamespace(media_store=_FakeMediaStore(), settings=None))
    asyncio.run(remote_video.run_job(store, job, app))
    assert "generate_video" not in calls          # 恢复路径绝不重提交
    assert calls == ["video_status"]
    assert job["status"] == "succeeded"


def test_remote_job_unknown_state_needs_manual(workdir, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import remote_video

    monkeypatch.setattr(remote_video, "call_tool",
                        lambda server, tool, args, timeout=0: {"task_id": "task-1", "task_status": "UNKNOWN"})
    monkeypatch.setattr(remote_video, "DEFAULT_POLL_SECONDS", 0)
    from app.teaching_video import VideoJobs
    store = VideoJobs(workdir / "jobs")
    job = _remote_job(store, workdir)
    app = SimpleNamespace(state=SimpleNamespace(media_store=_FakeMediaStore(), settings=None))
    asyncio.run(remote_video.run_job(store, job, app))
    assert job["status"] == "failed"
    assert job["error_code"] == "REMOTE_STATE_UNKNOWN"
    assert job["error_kind"] == "needs_manual"


def test_remote_job_cancel_before_submit(workdir, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import remote_video

    calls = []
    monkeypatch.setattr(remote_video, "call_tool",
                        lambda server, tool, args, timeout=0: calls.append(tool) or {})
    from app.teaching_video import VideoJobs
    store = VideoJobs(workdir / "jobs")
    job = _remote_job(store, workdir, cancel=True)
    app = SimpleNamespace(state=SimpleNamespace(media_store=_FakeMediaStore(), settings=None))
    asyncio.run(remote_video.run_job(store, job, app))
    assert calls == []
    assert job["status"] == "cancelled"


# ------------------------------------------------------------------ 可选 judge 与并发闸门

def test_judge_defaults_to_auto_on(monkeypatch):
    monkeypatch.delenv("JINKE_VIDEO_JUDGE", raising=False)
    assert vp.judge_enabled() is True          # 默认自动开启
    monkeypatch.setenv("JINKE_VIDEO_JUDGE", "auto")
    assert vp.judge_enabled() is True
    monkeypatch.setenv("JINKE_VIDEO_JUDGE", "1")
    assert vp.judge_enabled() is True
    monkeypatch.setenv("JINKE_VIDEO_JUDGE", "off")
    assert vp.judge_enabled() is False          # 显式关闭才关
    monkeypatch.setenv("JINKE_VIDEO_JUDGE", "0")
    assert vp.judge_enabled() is False


def test_judge_prompt_contains_sentences_only():
    narration = _valid_narration()
    text = vp.judge_prompt(narration)
    assert "这是一句完整的朗读文本" in text
    assert "actions" not in text and "audio_hash" not in text


def test_render_gate_reads_env(workdir, monkeypatch):
    import asyncio
    from app.teaching_video import _render_gate, VideoJobs
    monkeypatch.setenv("JINKE_VIDEO_MAX_RENDER", "1")
    store = VideoJobs(workdir / "jobs")

    async def scenario():
        return _render_gate(store), _render_gate(store)

    first, second = asyncio.run(scenario())
    assert first is second          # 同一个事件循环内复用
    assert first._value == 1        # 环境变量生效


# ------------------------------------------------------------------ 片段授权（发布链路）

def test_source_can_read_allows_clip_digest(workdir):
    from types import SimpleNamespace
    from app.teaching_video import VideoJobs
    from app.video_authoring import source_can_read

    store = VideoJobs(workdir / "jobs")
    job = vp.build_job(job_id="vjob_clip", kind="on-demand", tenant_id="t1", owner_id="u1",
                       attached_source_ids=["src-1"],
                       result={"digest": "a" * 64,
                               "clips": [{"index": 1, "digest": "b" * 64}]})
    store.save(job)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(teaching_video_jobs=store)))
    actor = SimpleNamespace(id="u1", tenant_id="t1")
    assert source_can_read(request, "src-1", "a" * 64, actor) is True    # 整段
    assert source_can_read(request, "src-1", "b" * 64, actor) is True    # 片段
    assert source_can_read(request, "src-2", "b" * 64, actor) is False   # 未插入的课件
    assert source_can_read(request, "src-1", "c" * 64, actor) is False   # 无关 digest


# ------------------------------------------------------------------ 教学视频 job 全链路（不依赖浏览器）

def test_lesson_video_job_succeeds_with_stubbed_render(workdir, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import teaching_video as tv
    from app.teaching_video import VideoJobs

    store = VideoJobs(workdir / "jobs")
    job = vp.build_job(job_id="vjob_lesson", kind="lesson_video", tenant_id="t1", owner_id="u1",
                       source_document_id="src", request={"size": "1280*720"}, narration_id="n1",
                       _narration={"scenes": []})
    vp.begin_node(job, "prepare_manifest")
    vp.finish_node(job, "prepare_manifest")
    folder = store.directory / "vjob_lesson"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    target = folder / "teaching-video.mp4"
    target.write_bytes(b"video-bytes")
    (folder / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\n一句字幕\n", encoding="utf-8")
    store.save(job)

    calls = []

    def fake_call(server, tool, args, timeout=0):
        calls.append((tool, args))
        return {"output_path": str(target), "duration_seconds": 1.0, "has_audio": True,
                "has_subtitles": True, "sentences": 1, "renderer": "test", "clips": []}

    monkeypatch.setattr(tv, "call_tool", fake_call)
    monkeypatch.setattr(tv, "probe", lambda path: {
        "streams": [{"codec_type": "video", "width": 1280, "height": 720}, {"codec_type": "audio"}],
        "format": {"duration": "1.0"}})

    class _Media:
        def save(self, data, *, suffix, meta):
            return {"digest": "d" * 64, "bytes": len(data)}

        def url(self, digest, source):
            return "/api/v1/media/x"

    asyncio.run(tv.run_job(store, job, _Media()))
    assert job["status"] == "succeeded"
    assert calls and calls[0][0] == "render_lesson_video"
    statuses = {node["name"]: node["status"] for node in job["nodes"]}
    assert statuses["render"] == "succeeded" and statuses["verify"] == "succeeded"
    assert statuses["publish"] == "succeeded"
    assert job["result"]["quality"]["subtitle_lines"] == 1
