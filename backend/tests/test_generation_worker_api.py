import asyncio
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import shutil

from app.generation_queue import JobRepository
from app.generation_worker import GenerationWorker
from app.main import create_app
from app.teaching_video import VideoJobs
from app.word_authoring import WordAuthoringStore
from test_qmd_api import workflow, ok  # noqa: F401
from test_word_authoring import authoring  # noqa: F401
from test_m1 import setup, teacher  # noqa: F401
from test_narration import course  # noqa: F401
from test_teaching_video import fake_renderer, ready
from test_video_authoring import install


def enable_worker(app):
    app.state.settings.generation_execution = 'worker'
    repo = JobRepository(app.state.engine)
    app.state.generation_repository = repo
    app.state.word_authoring_store = WordAuthoringStore(app.state.word_authoring_store.root, repo)
    app.state.teaching_video_jobs = VideoJobs(Path(app.state.settings.qmd_storage_dir).parent/'video-jobs', repo)
    return repo


def test_web_only_enqueues_worker_runs_and_web_restart_reads_authoritative_state(authoring):
    app, _, client, source_id, calls = authoring
    repo = enable_worker(app)
    job = ok(client.post('/word-authoring/jobs', {'source_document_id': source_id}))
    assert calls == [] and app.state.word_authoring_tasks == {}
    assert job['status'] == 'queued'
    asyncio.run(GenerationWorker(app, 'synthetic').run_once())
    assert calls == ['making', 'reviewing']
    completed = ok(client.get('/word-authoring/jobs/'+job['job_id']))
    assert completed['status'] == 'succeeded' and completed['bundle_url']
    restarted = create_app(app.state.settings)
    assert restarted.state.word_authoring_store.jobs[job['job_id']]['status'] == 'succeeded'
    assert repo.get(job['job_id'])['status'] == 'succeeded'
    assert client.get('/word-authoring/jobs/'+job['job_id']+'/bundle').status_code == 200


def test_pause_before_claim_never_calls_runtime_and_retry_reuses_original(authoring):
    app, _, client, source_id, calls = authoring
    enable_worker(app)
    job = ok(client.post('/word-authoring/jobs', {'source_document_id': source_id}))
    paused = ok(client.post('/word-authoring/jobs/'+job['job_id']+'/pause'))
    assert paused['status'] == 'paused'
    worker = GenerationWorker(app, 'synthetic')
    assert not asyncio.run(worker.run_once()) and not calls
    resumed = ok(client.post('/word-authoring/jobs', {'source_document_id': source_id, 'retry_job_id': job['job_id']}))
    assert resumed['job_id'] != job['job_id']
    asyncio.run(worker.run_once())
    assert ok(client.get('/word-authoring/jobs/'+resumed['job_id']))['status'] == 'succeeded'


def test_changed_source_blocks_worker_before_provider_call(authoring):
    app, _, client, source_id, calls = authoring
    repo = enable_worker(app)
    job = ok(client.post('/word-authoring/jobs', {'source_document_id': source_id}))
    item = app.state.qmd_store.get(source_id)
    app.state.qmd_store.new_revision(item, 'synthetic-edit')
    asyncio.run(GenerationWorker(app, 'synthetic').run_once())
    assert not calls
    assert repo.get(job['job_id'])['error_code'] == 'WORD_JOB_CONTEXT_CHANGED'


def test_running_pause_reaches_worker_without_overwriting_state(authoring, monkeypatch):
    from app import word_authoring
    app, _, client, source_id, calls = authoring
    enable_worker(app)
    started = Event()
    async def blocked(*args):
        calls.append('started')
        started.set()
        await asyncio.Event().wait()
    monkeypatch.setattr(word_authoring, '_run_runtime', blocked)
    job = ok(client.post('/word-authoring/jobs', {'source_document_id':source_id}))
    with ThreadPoolExecutor(1) as executor:
        running = executor.submit(lambda: asyncio.run(GenerationWorker(app, 'synthetic', poll_seconds=.02).run_once()))
        assert started.wait(10)
        pause = ok(client.post('/word-authoring/jobs/'+job['job_id']+'/pause'))
        assert pause['pause_requested'] and pause['status'] in {'running', 'paused'}
        running.result(timeout=10)
    assert ok(client.get('/word-authoring/jobs/'+job['job_id']))['status'] == 'paused'
    assert calls == ['started']


def test_moved_worker_history_still_previews_and_downloads(authoring, tmp_path):
    from app.qmd import QmdStore
    app, _, client, source_id, _ = authoring
    repo = enable_worker(app)
    job = ok(client.post('/word-authoring/jobs', {'source_document_id':source_id}))
    asyncio.run(GenerationWorker(app, 'synthetic').run_once())
    moved = tmp_path/'m'  # Keep synthetic deep checkpoint names below Windows MAX_PATH.
    shutil.copytree(app.state.qmd_store.storage_dir, moved)
    app.state.qmd_store = QmdStore(moved)
    app.state.word_authoring_store = WordAuthoringStore(moved/'word-authoring', repo)
    completed = ok(client.get('/word-authoring/jobs/'+job['job_id']))
    assert completed['status'] == 'succeeded'
    assert client.http.get(completed['preview_url']).status_code == 200
    assert client.get('/word-authoring/jobs/'+job['job_id']+'/bundle').status_code == 200


def test_video_on_demand_only_queues_then_worker_dubs_and_renders(setup, monkeypatch, tmp_path):
    app, _, admin, factory = setup
    client, _ = teacher(admin, factory)
    calls = install(app, monkeypatch, tmp_path)
    enable_worker(app)
    created = ok(client.write('/teaching-video-jobs', {'topic':'机会成本'}), (202,))
    assert not calls and not app.state.narration_tts.calls
    worker = GenerationWorker(app, 'synthetic-video')
    assert asyncio.run(worker.run_once())
    job = ok(client.get('/teaching-video-jobs/'+created['job_id']))
    assert job['status'] == 'succeeded', job
    assert calls and app.state.narration_tts.calls
    events = ok(client.get('/teaching-video-jobs/'+created['job_id']+'/events'))['items']
    assert [e['seq'] for e in events] == list(range(1, len(events)+1))
    assert client.http.get(job['result']['url']).status_code == 200


def test_lesson_video_manifest_nodes_are_persisted_before_claim(course, monkeypatch):
    app, _, _, client, _ = course
    source, narration = ready(course)
    calls = []
    fake_renderer(monkeypatch, calls)
    repo = enable_worker(app)
    created = ok(client.write('/source-documents/'+source+'/teaching-video-jobs', {'narration_id': narration}), (202,))
    assert not calls
    stored = repo.get(created['job_id'])
    assert next(n for n in stored['nodes'] if n['name'] == 'prepare_manifest')['status'] == 'succeeded'
    asyncio.run(GenerationWorker(app, 'synthetic-video').run_once())
    assert ok(client.get('/teaching-video-jobs/'+created['job_id']))['status'] == 'succeeded'


def test_retry_dispatches_by_video_kind(monkeypatch):
    from app import teaching_video, video_authoring, remote_video
    from fastapi import BackgroundTasks
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(media_store=object())))
    store = SimpleNamespace(repository=None)
    calls = []
    async def local(*args): calls.append('local')
    async def demand(*args): calls.append('on-demand')
    async def remote(*args): calls.append('remote')
    monkeypatch.setattr(teaching_video, 'run_job', local)
    monkeypatch.setattr(video_authoring, 'produce', demand)
    monkeypatch.setattr(remote_video, 'run_job', remote)
    for kind in ['lesson_video', 'on-demand', 'remote_video']:
        background = BackgroundTasks()
        teaching_video.dispatch(request, background, store, {'kind':kind})
        asyncio.run(background())
    assert calls == ['local', 'on-demand', 'remote']
