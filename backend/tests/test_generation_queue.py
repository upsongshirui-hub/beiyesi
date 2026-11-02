"""Synthetic transactional/process checks; never start a paid runtime."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import multiprocessing
from pathlib import Path
from types import SimpleNamespace
import json
import time
import shutil
from threading import Event, Timer

import pytest
from sqlalchemy import create_engine

from app.core import AppError
from app.generation_queue import DatabaseJobs, JobRepository, LeaseLost, lease_context
from app.generation_worker import GenerationWorker


def repository(path, **kwargs):
    return JobRepository(create_engine('sqlite:///'+str(path), connect_args={'timeout': 10}), **kwargs)


def word(job_id='wa_test', **kwargs):
    return {'job_id': job_id, 'owner_id': 'teacher', 'tenant_id': 'school',
            'source_document_id': job_id, 'status': 'queued', **kwargs}


def claim_in_process(database, root, results):
    repo = repository(database)
    result = repo.claim('child', [root])
    if result:
        # The execution marker is deliberately external to the task DB.
        with (Path(root)/'execution-markers.txt').open('a') as output:
            output.write(result['job_id']+'\n')
    results.put(bool(result))


def long_worker_process(database, root):
    """Real worker lifecycle, synthetic dispatch, separate OS process."""
    repo = repository(database)
    root = Path(root)
    app = SimpleNamespace(state=SimpleNamespace(generation_repository=repo,
        word_authoring_store=SimpleNamespace(root=root),
        teaching_video_jobs=SimpleNamespace(directory=root/'video')))
    async def run():
        worker = GenerationWorker(app, 'child', lease_seconds=15, poll_seconds=.05)
        worker.validate = lambda claim: None
        async def dispatch(claim):
            job = claim['job']
            job.update(status='running', progress=12.3)
            repo.save('word', root, job)
            (root/'started.txt').write_text('checkpoint retained')
            while not (root/'release.txt').exists():
                await asyncio.sleep(.05)
            job.update(status='succeeded', progress=100)
            repo.save('word', root, job)
        worker.dispatch = dispatch
        await worker.run_once()
    asyncio.run(run())


def await_file(path, timeout=15):
    deadline = time.monotonic()+timeout
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(.02)
    assert path.exists(), str(path)


def test_worker_process_survives_new_web_store_then_hard_crash_is_not_replayed(tmp_path):
    from app.word_authoring import WordAuthoringStore
    path = tmp_path/'site.db'
    repo = repository(path)
    repo.save('word', tmp_path, word())
    repo.enqueue('wa_test')
    process = multiprocessing.get_context('spawn').Process(target=long_worker_process, args=(path, tmp_path))
    process.start()
    try:
        await_file(tmp_path/'started.txt')
        restarted = WordAuthoringStore(tmp_path, repository(path))
        assert restarted.jobs['wa_test']['status'] == 'running'
        assert restarted.jobs['wa_test']['progress'] == 12.3
        # Hard stop intentionally bypasses worker cleanup, then advance the
        # synthetic reaper clock instead of waiting 15 real seconds.
        process.terminate()
        process.join(10)
        future = repository(path, clock=lambda: time.time()+60)
        assert future.reap_expired() == 1
        assert future.get('wa_test')['execution_unconfirmed']
        assert future.claim('replacement', [tmp_path]) is None
        assert (tmp_path/'started.txt').read_text() == 'checkpoint retained'
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)


def test_worker_process_finishes_and_other_process_reads_latest_state(tmp_path):
    repo = repository(tmp_path/'site.db')
    repo.save('word', tmp_path, word())
    repo.enqueue('wa_test')
    process = multiprocessing.get_context('spawn').Process(target=long_worker_process, args=(tmp_path/'site.db', tmp_path))
    process.start()
    try:
        await_file(tmp_path/'started.txt')
        (tmp_path/'release.txt').write_text('finish')
        process.join(15)
        assert process.exitcode == 0
        assert repository(tmp_path/'site.db').get('wa_test')['status'] == 'succeeded'
    finally:
        if process.is_alive():
            process.terminate()
        process.join(10)


def test_two_processes_claim_once_and_queue_survives_new_repository(tmp_path):
    path = tmp_path/'site.db'
    repo = repository(path)
    repo.save('word', tmp_path, word())
    repo.enqueue('wa_test')
    context = multiprocessing.get_context('spawn')
    results = context.Queue()
    processes = [context.Process(target=claim_in_process, args=(path, tmp_path, results)) for _ in range(2)]
    for process in processes:
        process.start()
    for process in processes:
        process.join(20)
        assert process.exitcode == 0
    assert sorted(results.get(timeout=2) for _ in processes) == [False, True]
    assert (tmp_path/'execution-markers.txt').read_text().splitlines() == ['wa_test']
    assert repository(path).get('wa_test')['status'] == 'queued'


def test_active_source_unique_across_independent_connections(tmp_path):
    repo = repository(tmp_path/'site.db')
    def create(index):
        try:
            repo.save('word', tmp_path, word('wa_'+str(index), source_document_id='same-source'))
            return True
        except AppError as error:
            assert error.code == 'GENERATION_JOB_ACTIVE'
            return False
    with ThreadPoolExecutor(2) as executor:
        assert sorted(executor.map(create, [1, 2])) == [False, True]


def test_control_survives_stale_worker_save_and_late_success(tmp_path):
    repo = repository(tmp_path/'site.db')
    job = word()
    repo.save('word', tmp_path, job)
    repo.enqueue(job['job_id'])
    claim = repo.claim('first', [tmp_path])
    context = lease_context.set((claim['job_id'], claim['token']))
    try:
        stale = claim['job']
        stale['status'] = 'running'
        repo.save('word', tmp_path, stale)
        current = repo.control(stale['job_id'], 'pause')
        assert current['status'] == 'running' and current['pause_requested']
        stale.update(status='succeeded', pause_requested=False)
        repo.save('word', tmp_path, stale)
        assert repo.get(stale['job_id'])['status'] == 'paused'
        repo.finish(claim)
    finally:
        lease_context.reset(context)
    assert repo.get(job['job_id'])['pause_requested']


def test_expired_lease_interrupts_without_requeue_and_fences_old_writer(tmp_path):
    now = [1000]
    repo = repository(tmp_path/'site.db', clock=lambda: now[0])
    repo.save('word', tmp_path, word())
    repo.enqueue('wa_test')
    claim = repo.claim('crashed', [tmp_path], 15)
    now[0] += 16
    assert repo.reap_expired() == 1
    assert repo.get('wa_test')['status'] == 'interrupted'
    assert repo.claim('replacement', [tmp_path]) is None
    context = lease_context.set(('wa_test', claim['token']))
    try:
        with pytest.raises(LeaseLost):
            repo.save('word', tmp_path, claim['job'])
        with pytest.raises(LeaseLost):
            repo.finish(claim)
    finally:
        lease_context.reset(context)


def test_queued_pause_never_claims_and_stale_api_updates_conflict(tmp_path):
    repo = repository(tmp_path/'site.db')
    job = word()
    repo.save('word', tmp_path, job)
    repo.enqueue('wa_test')
    repo.control('wa_test', 'pause')
    assert repo.claim('worker', [tmp_path]) is None
    assert repo.get('wa_test')['status'] == 'paused'
    with pytest.raises(AppError):
        repo.save('word', tmp_path, job)


def test_only_prepared_complete_inputs_can_enqueue_and_root_mismatch_cannot_claim(tmp_path):
    repo = repository(tmp_path/'site.db')
    repo.save('word', tmp_path, word())
    assert repo.claim('worker', [tmp_path]) is None
    repo.enqueue('wa_test')
    assert repo.claim('worker', [tmp_path/'different']) is None
    assert repo.get('wa_test', tmp_path/'different') is None


def test_json_import_is_idempotent_retains_history_and_never_replays_active(tmp_path):
    repo = repository(tmp_path/'site.db')
    legacy = word(status='running')
    repo.save('word', tmp_path, legacy, importing=True)
    repo.save('word', tmp_path, word(status='succeeded'), importing=True)
    assert repo.get('wa_test')['status'] == 'interrupted'
    assert repo.claim('worker', [tmp_path]) is None
    assert len(DatabaseJobs(repo, 'word', tmp_path)) == 1


def test_uncertain_execution_blocks_same_directory_retry_until_operator_ack(tmp_path):
    now = [1000]
    repo = repository(tmp_path/'site.db', clock=lambda: now[0])
    job = word(kind='on-demand')
    repo.save('video', tmp_path, job)
    repo.enqueue(job['job_id'])
    repo.claim('old', [tmp_path], 15)
    now[0] += 16
    repo.reap_expired()
    retry = repo.get(job['job_id'])
    retry['status'] = 'queued'
    with pytest.raises(AppError, match='旧执行器'):
        repo.save('video', tmp_path, retry)
    repo.acknowledge_stopped(job['job_id'])
    assert repo.claim('new', [tmp_path]) is None  # acknowledgment does not enqueue.
    retry = repo.get(job['job_id'])
    retry['status'] = 'queued'
    repo.save('video', tmp_path, retry)
    repo.enqueue(job['job_id'])
    assert repo.claim('new', [tmp_path]) is not None


def test_prepared_crash_is_released_without_execution(tmp_path):
    now = [1000]
    repo = repository(tmp_path/'site.db', clock=lambda: now[0])
    repo.save('word', tmp_path, word())
    now[0] += 301
    assert repo.reap_expired() == 1
    assert repo.get('wa_test')['status'] == 'interrupted'
    assert not repo.get('wa_test')['execution_unconfirmed']
    assert repo.claim('new', [tmp_path]) is None


@pytest.mark.parametrize('running', [False, True])
def test_confirmed_video_cancel_can_start_fresh_retry_controls(tmp_path, running):
    repo = repository(tmp_path/'site.db')
    job = word(kind='lesson_video')
    repo.save('video', tmp_path, job)
    repo.enqueue(job['job_id'])
    claim = repo.claim('old', [tmp_path]) if running else None
    repo.control(job['job_id'], 'cancel')
    if claim:
        context = lease_context.set((claim['job_id'], claim['token']))
        try:
            claim['job']['status'] = 'cancelled'
            repo.save('video', tmp_path, claim['job'])
            repo.finish(claim)
        finally:
            lease_context.reset(context)
    retry = repo.get(job['job_id'])
    retry.update(status='queued', cancel_requested=False)
    repo.save('video', tmp_path, retry)
    repo.enqueue(job['job_id'])
    new = repo.claim('new', [tmp_path])
    assert not new['job']['cancel_requested']


def test_import_event_counter_preserves_journal_ahead_of_last_job_save(tmp_path):
    from app.teaching_video import VideoJobs
    from app.video_pipeline import append_event, read_events
    folder = tmp_path/'vjob_legacy'
    folder.mkdir()
    (folder/'job.json').write_text(json.dumps({'job_id':'vjob_legacy', 'status':'succeeded', 'event_seq':0}))
    (folder/'events.ndjson').write_text(json.dumps({'seq':1, 'message':'legacy'})+'\n')
    store = VideoJobs(tmp_path, repository(tmp_path/'site.db'))
    job = store.items['vjob_legacy']
    append_event(store, job, 'completed', message='new')
    assert [e['message'] for e in read_events(store, job['job_id'])] == ['legacy', 'new']


def test_moved_workspace_keeps_database_history_and_claim_uses_new_path(tmp_path):
    old, new = tmp_path/'old', tmp_path/'new'
    old.mkdir()
    repo = repository(tmp_path/'site.db')
    done = word(status='succeeded')
    repo.save('word', old, done)
    queued = word('wa_queued')
    repo.save('word', old, queued)
    repo.enqueue(queued['job_id'])
    shutil.copytree(old, new)
    assert repo.get(done['job_id'], new)['status'] == 'succeeded'
    assert len(DatabaseJobs(repo, 'word', new)) == 2
    claim = repo.claim('moved', [new])
    assert Path(claim['root']) == new.resolve()
    repo.save('word', new, deepcopy(done), importing=True)  # Same legacy id is safe after moving.


def test_fresh_database_map_and_transactional_event_numbers(tmp_path):
    first = repository(tmp_path/'site.db')
    second = repository(tmp_path/'site.db')
    job = word(kind='lesson_video')
    first.save('video', tmp_path, job)
    first.add_event(job, {'message': 'one'})
    assert DatabaseJobs(second, 'video', tmp_path)['wa_test']['event_seq'] == 1
    latest = second.get('wa_test')
    second.add_event(latest, {'message': 'two'})
    assert [event['seq'] for event in first.read_events('wa_test')] == [1, 2]


def test_shutdown_cancels_runner_retains_checkpoint_and_does_not_replay(tmp_path):
    repo = repository(tmp_path/'site.db')
    root = tmp_path/'word'
    root.mkdir()
    video = tmp_path/'video'
    video.mkdir()
    app = SimpleNamespace(state=SimpleNamespace(generation_repository=repo,
        word_authoring_store=SimpleNamespace(root=root), teaching_video_jobs=SimpleNamespace(directory=video)))
    repo.save('word', root, word())
    repo.enqueue('wa_test')
    async def scenario():
        worker = GenerationWorker(app, 'test', poll_seconds=.01)
        worker.validate = lambda claim: None
        async def dispatch(claim):
            job = claim['job']
            job['status'] = 'running'
            repo.save('word', root, job)
            (root/'checkpoint.txt').write_text('retained')
            worker.stop.set()
            await asyncio.Event().wait()
        worker.dispatch = dispatch
        await worker.run_once()
    asyncio.run(scenario())
    assert (root/'checkpoint.txt').read_text() == 'retained'
    assert repo.get('wa_test')['status'] == 'interrupted'
    assert repo.claim('replacement', [root, video]) is None


def test_monitor_failure_with_live_video_thread_requires_stopped_confirmation(tmp_path):
    repo = repository(tmp_path/'site.db')
    video = tmp_path/'video'
    video.mkdir()
    app = SimpleNamespace(state=SimpleNamespace(generation_repository=repo,
        word_authoring_store=SimpleNamespace(root=tmp_path/'word'), teaching_video_jobs=SimpleNamespace(directory=video)))
    repo.save('video', video, word(kind='on-demand'))
    repo.enqueue('wa_test')
    release = Event()
    original_heartbeat = repo.heartbeat
    def heartbeat(worker_id):
        if repo.get('wa_test')['status'] == 'running':
            raise RuntimeError('synthetic monitor failure')
        original_heartbeat(worker_id)
    repo.heartbeat = heartbeat
    async def scenario():
        worker = GenerationWorker(app, 'test', poll_seconds=.01)
        worker.validate = lambda claim: None
        async def dispatch(claim):
            claim['job']['status'] = 'running'
            repo.save('video', video, claim['job'])
            await asyncio.to_thread(release.wait, 2)
        worker.dispatch = dispatch
        timer = Timer(.5, release.set)
        timer.start()
        try:
            await worker.run_once()
        finally:
            release.set()
            timer.join()
    asyncio.run(scenario())
    stopped = repo.get('wa_test')
    assert stopped['execution_unconfirmed']
    stopped['status'] = 'queued'
    with pytest.raises(AppError):
        repo.save('video', video, stopped)
