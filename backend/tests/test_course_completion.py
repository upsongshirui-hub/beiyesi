from types import SimpleNamespace
from app.qmd import _source_activity
import pytest
from test_m1 import setup, teacher, ok
from test_generation_cancel import _upload_and_confirm

def test_existing_resources_are_not_complete_until_all_scoped_tasks_finish(setup):
    app, _, admin, factory = setup
    instructor, actor = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, 'qmd_to_resources', 'design-review-v1')
    store._items[source_id]['state'] = 'resources_ready'
    rows = ok(instructor.get('/source-documents'))['items']
    row = next(r for r in rows if r['source_document_id'] == source_id)
    assert row['active_task_count'] == 1
    assert row['latest_generation_job']['status'] == 'queued'
    store.update_job(job['job_id'], status='succeeded', result={'resources': []})
    app.state.generation_tasks = {job['job_id']: SimpleNamespace(done=lambda: False)}
    view = ok(instructor.get('/generation-jobs/' + job['job_id']))
    assert view['completion_ready'] is False
    assert instructor.get('/generation-jobs/' + job['job_id'] + '/result').status_code == 409
    app.state.generation_tasks.clear()
    view = ok(instructor.get('/generation-jobs/' + job['job_id']))
    assert view['completion_ready'] is True and view['active_task_count'] == 0
    assert instructor.get('/generation-jobs/' + job['job_id'] + '/result').status_code == 200


@pytest.mark.parametrize('evidence', [
    {'delivery': {'status': 'editable_with_suggestions'}},
    {'final_review_report': {'verdict': 'revise', 'issues': [{'issue_id': 'open'}]}},
])
def test_saved_content_with_unresolved_review_remains_a_draft(setup, evidence):
    app, _, admin, factory = setup
    instructor, actor = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    store.put_resources(source_id, {'resources': [], 'generation_evidence': evidence})
    row = next(r for r in ok(instructor.get('/source-documents'))['items']
               if r['source_document_id'] == source_id)
    assert row['status'] == 'resources_review_draft'
    store.put_resources(source_id, {'resources': [], 'generation_evidence': {
        'delivery': {'status': 'editable'}, 'final_review_report': {'verdict': 'pass', 'issues': []}}})
    assert store.get(source_id)['state'] == 'resources_ready'


def test_related_narration_blocks_completion_but_other_sources_do_not(setup):
    app, _, admin, factory = setup
    instructor, actor = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, 'qmd_to_resources')
    store.update_job(job['job_id'], status='succeeded', result={'resources': []})
    seen = []
    def active_jobs(request_actor, request_source):
        seen.append(request_source)
        return [{'job_id': 'narration-test', 'status': 'running'}] if request_source == source_id else []
    app.state.narration_store = SimpleNamespace(active_jobs=active_jobs)
    view = ok(instructor.get('/generation-jobs/' + job['job_id']))
    assert view['completion_ready'] is False
    assert view['active_task_count'] == 1
    assert instructor.get('/generation-jobs/' + job['job_id'] + '/result').status_code == 409
    assert seen and all(value == source_id for value in seen)


def test_moved_installation_uses_its_local_source_and_interrupts_finalizing(setup, tmp_path):
    import shutil
    from pathlib import Path
    from app.qmd import QmdStore
    app, _, admin, factory = setup
    instructor, actor = teacher(admin, factory)
    source_id = _upload_and_confirm(instructor)
    store = app.state.qmd_store
    job = store.create_job(source_id, 'qmd_to_resources')
    store.update_job(job['job_id'], status='finalizing')
    destination = tmp_path / 'moved-materials'
    shutil.copytree(store.storage_dir, destination)
    restored = QmdStore(destination)
    assert Path(restored.get(source_id)['path']) == destination / f'{source_id}.source'
    assert Path(restored.get(source_id)['path']).read_bytes()
    assert restored.job(job['job_id'])['status'] == 'interrupted'
