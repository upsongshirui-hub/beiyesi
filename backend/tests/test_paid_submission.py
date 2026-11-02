"""Single-web-process budget regression; only isolated files and fake providers."""
from types import SimpleNamespace

import pytest

from app import budget
from app.core import AppError
from app.teaching_video import VideoJobs
from app.word_authoring import WordAuthoringStore
from test_word_authoring import authoring  # noqa: F401
from test_qmd_api import workflow  # noqa: F401
from test_m1 import setup  # noqa: F401


def test_voice_quota_rejection_preserves_existing_audio(tmp_path, monkeypatch):
    import asyncio
    from copy import deepcopy
    from app import narration
    request = request_with_jobs(tmp_path)
    actor = SimpleNamespace(id='teacher', tenant_id='school')
    request.app.state.narration_store = SimpleNamespace()
    record = {'source_document_id':'synthetic-source', 'status':'ready',
              'scenes':[{'sentences':[{'audio_hash':'kept-audio', 'duration_ms':1000,
                                        'timing':{'start':0,'end':1000}}]}]}
    before = deepcopy(record)
    monkeypatch.setattr(narration, '_write_store', lambda request: SimpleNamespace(get=lambda *args: record))
    monkeypatch.setattr(narration, '_tts_for', lambda app: SimpleNamespace(configured=True, default_voice='longxiaochun_v2'))
    def full(*args, **kwargs):
        raise AppError(429, 'PAID_DAILY_LIMIT_EXCEEDED', 'synthetic full quota')
    monkeypatch.setattr(budget, 'assert_paid_capacity', full)
    with pytest.raises(AppError) as captured:
        asyncio.run(narration.update_voice('synthetic-narration', narration.VoiceRequest(), request,
                                          actor=actor, db=SimpleNamespace(commit=lambda: None)))
    assert captured.value.status == 429
    assert record == before


def test_shared_submission_lock_prevents_cross_family_race(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    request = request_with_jobs(tmp_path)
    barrier = Barrier(2)
    def submit(family):
        barrier.wait()
        try:
            with budget.paid_submission(request):
                budget.assert_paid_capacity(request)
                job = {"job_id": family + "_one", "status": "queued",
                       "tenant_id": "school", "owner_id": "teacher",
                       "created_at": "2026-11-02T00:00:00+00:00"}
                if family == "word":
                    store = request.app.state.word_authoring_store
                    store.jobs[job["job_id"]] = job
                    store.update(job)
                else:
                    request.app.state.teaching_video_jobs.save(job)
            return "accepted"
        except AppError as exc:
            return exc.code
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(submit, ["word", "video"])) == [
            "PAID_CONCURRENCY_EXCEEDED", "accepted"]


def test_worker_budget_reads_fresh_queue_and_retries_survive_restart(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from app.generation_queue import JobRepository
    from app.video_pipeline import build_job, reset_for_retry
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    engine = create_engine("sqlite:///" + str(tmp_path / "queue.db"))
    request = request_with_jobs(tmp_path, JobRepository(engine))
    store = request.app.state.teaching_video_jobs
    job = build_job(job_id="vjob_budget", kind="on-demand", tenant_id="school",
                    owner_id="teacher")
    budget.record_paid_attempt(job)
    store.save(job)
    store.repository.enqueue(job["job_id"])
    # A second repository/worker updates the authority, independent of web state.
    other = JobRepository(engine)
    with pytest.raises(AppError):
        budget.assert_paid_capacity(request)
    current = other.get(job["job_id"])
    current["status"] = "failed"
    other.save("video", store.directory, current)
    assert budget.assert_paid_capacity(request)["active"] == 0
    current = other.get(job["job_id"])
    reset_for_retry(current)
    budget.record_paid_attempt(current)
    other.save("video", store.directory, current)
    current = other.get(job["job_id"])
    current["status"] = "failed"
    other.save("video", store.directory, current)
    restarted = request_with_jobs(tmp_path, JobRepository(engine))
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "2")
    with pytest.raises(AppError) as captured:
        budget.assert_paid_capacity(restarted)
    assert captured.value.code == "PAID_DAILY_LIMIT_EXCEEDED"
    assert captured.value.details["today"] == 2


def test_failed_synchronous_supplier_action_releases_active_capacity(workflow, monkeypatch):
    from app.document_repository import narration_store_for
    from test_qmd_api import uploaded
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    actor = SimpleNamespace(id="teacher", tenant_id=app.state.settings.tenant_id)
    request = SimpleNamespace(app=app)
    with pytest.raises(RuntimeError):
        with budget.paid_operation(request, actor, action="synthetic", source_id=source_id):
            with pytest.raises(AppError):
                budget.assert_paid_capacity(request)
            raise RuntimeError("fake provider failed")
    assert budget.assert_paid_capacity(request)["active"] == 0
    assert list(narration_store_for(app)._jobs.values())[-1]["status"] == "failed"


def test_deduplicated_video_does_not_consume_new_daily_capacity(setup, monkeypatch, tmp_path):
    from test_m1 import teacher
    from test_video_authoring import install
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    install(app, monkeypatch, tmp_path)
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "1")
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "0")
    brief = {"topic": "机会成本", "minutes": 1}
    first = client.write("/teaching-video-jobs", brief)
    assert first.status_code == 202, first.text
    repeat = client.write("/teaching-video-jobs", brief)
    assert repeat.status_code == 202, repeat.text
    assert repeat.json()["job_id"] == first.json()["job_id"]
    other = client.write("/teaching-video-jobs", {"topic": "边际收益", "minutes": 1})
    assert other.status_code == 429, other.text
    assert len(app.state.teaching_video_jobs.items) == 1



def request_with_jobs(tmp_path, repository=None):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        settings=SimpleNamespace(tenant_id="school"),
        qmd_store=SimpleNamespace(_jobs={}),
        word_authoring_store=WordAuthoringStore(tmp_path / "word", repository),
        teaching_video_jobs=VideoJobs(tmp_path / "video", repository))))


def test_word_route_obeys_existing_daily_limit(authoring, monkeypatch):
    app, _, client, source_id, calls = authoring
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "1")
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "0")
    previous = app.state.qmd_store.create_job(source_id, "word_to_qmd")
    app.state.qmd_store.update_job(previous["job_id"], status="succeeded")
    response = client.post("/word-authoring/jobs", {"source_document_id": source_id})
    assert response.status_code == 429, response.text
    assert response.json()["code"] == "PAID_DAILY_LIMIT_EXCEEDED"
    assert not calls
    assert not app.state.word_authoring_store.jobs


def test_video_jobs_are_in_the_existing_global_budget(tmp_path, monkeypatch):
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    request = request_with_jobs(tmp_path)
    request.app.state.teaching_video_jobs.save({
        "job_id": "vjob_active", "status": "queued", "tenant_id": "school",
        "owner_id": "teacher"})
    with pytest.raises(AppError) as captured:
        budget.assert_paid_capacity(request)
    assert captured.value.code == "PAID_CONCURRENCY_EXCEEDED"


def test_remote_direction_is_admitted_before_planning_and_duplicate_is_reused(workflow, monkeypatch):
    from app import video_api, teaching_video
    from test_qmd_api import uploaded
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    planning = []
    async def plan(*args):
        planning.append(True)
        return {"description": "synthetic planned video"}
    monkeypatch.setattr(video_api, "_plan_direction", plan)
    # Preserve queued state; no renderer or remote tool is invoked.
    monkeypatch.setattr(teaching_video, "dispatch", lambda *args: None)
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "1")
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    brief = {"mode": "direction", "direction": "用曲线讲解机会成本"}
    path = f"/source-documents/{source_id}/remote-video-jobs"
    first = client.post(path, brief)
    assert first.status_code == 202, first.text
    repeat = client.post(path, brief)
    assert repeat.status_code == 202, repeat.text
    assert repeat.json()["job_id"] == first.json()["job_id"]
    assert len(planning) == 1
    blocked = client.post(path, {"mode": "direction", "direction": "另一个视频"})
    assert blocked.status_code == 429, blocked.text
    assert len(planning) == 1


def test_remote_preparation_failure_does_not_leave_active_capacity(workflow, monkeypatch):
    from app import video_api
    from test_qmd_api import uploaded
    app, _, factory = workflow
    client = factory()
    source_id, _ = uploaded(client)
    async def broken(*args):
        raise AppError(503, "FAKE_PLAN_FAILED", "synthetic planning failure")
    monkeypatch.setattr(video_api, "_plan_direction", broken)
    monkeypatch.setenv("PAID_DAILY_JOB_LIMIT", "0")
    monkeypatch.setenv("PAID_CONCURRENCY_LIMIT", "1")
    response = client.post(f"/source-documents/{source_id}/remote-video-jobs",
                           {"mode": "direction", "direction": "测试失败"})
    assert response.status_code == 503, response.text
    usage = budget.assert_paid_capacity(SimpleNamespace(app=app))
    assert usage["active"] == 0 and usage["today"] == 1
    # This is a new explicit teacher attempt; no video was ever dispatched.
    response = client.post(f"/source-documents/{source_id}/remote-video-jobs",
                           {"mode": "direction", "direction": "测试失败"})
    assert response.status_code == 503, response.text
    usage = budget.assert_paid_capacity(SimpleNamespace(app=app))
    assert usage['active'] == 0 and usage['today'] == 2
