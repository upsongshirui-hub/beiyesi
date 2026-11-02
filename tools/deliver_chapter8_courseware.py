"""Install the verified acceptance artifact as a new teacher draft, without publishing."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
FOLDER = ROOT / 'artifacts/chapter8-acceptance-20261018'
MATERIALS = ROOT / 'artifacts/authoring-upgrade-20261018/live/materials'
SOURCE_ID = 'src_67299ad206294249868e88f437d9f0eb'
ORIGINAL_JOB = 'job_5bb2bcb3d2d44e4eb4d91a9dbb3a2838'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def assert_idle():
    for folder, pattern in [('materials', 'job_*.json'), ('narration', 'narjob_*.json'),
                            ('video-jobs', '*/job.json'), ('media-tasks', '*.json')]:
        for path in (ROOT / 'backend/data' / folder).glob(pattern):
            if read(path).get('status') in {'queued', 'running', 'finalizing'}:
                raise RuntimeError('A live task prevents replacing the process or packaging data: ' + path.name)


def main():
    import start_platform as launcher
    from app.qmd import QmdStore, QmdDocument, SourceDocument, DirectoryConfirmation, _attach_quality_gate, _frontend_blocks, serialize_qmd, _canonical_resources
    from app.lesson_export import export_html
    from app.authoring_cases import planning_examples
    from app.authoring_skills import skill_info
    assert_idle()
    candidate_path = FOLDER / 'final-candidate.json'
    item = read(candidate_path)
    final = read(FOLDER / 'targeted-final-review.json')
    assert hashlib.sha256(candidate_path.read_bytes()).hexdigest() == final['candidate_sha256']
    assert final['report']['verdict'] == 'pass' and not final['report']['issues']
    browser = read(FOLDER / 'browser-report.json')
    assert browser['checks'] and all(row['passed'] for row in browser['checks'])
    assert not browser.get('exception')
    qmd = QmdDocument.model_validate(item['qmd'])
    export_item = {**item, 'qmd': qmd, 'source': SourceDocument.model_validate(item['source']), 'preview_prerequisite_blocks': []}
    tested_html = (FOLDER / 'chapter8-sections-8.1-8.2.html').read_text(encoding='utf-8')
    assert export_html(export_item) == tested_html, 'Browser report must correspond to the current candidate.'
    evidence = item['resources']['generation_evidence']
    evidence['final_review_report'] = final['report']
    evidence.setdefault('review_history', []).append({'stage': 'targeted_final_review', 'report': final['report']})
    evidence['browser_acceptance'] = {'checks': len(browser['checks']), 'passed': True,
        'artifact_sha256': hashlib.sha256(tested_html.encode()).hexdigest(), 'report': browser,
        'scope': 'Desktop Chromium actual exported lesson; controls, every answer, all visible Python units, formulas and source figures.'}
    evidence['execution_report']['browser_ui_tested'] = True
    for row in evidence['execution_report']['items']:
        row['browser_ui_tested'] = True
        row['browser_evidence'] = 'browser_acceptance'
    evidence['delivery'] = {**evidence['delivery'], 'status': 'editable', 'content_review_passed': True,
        'teacher_confirmed': False, 'targeted_revision_verified': True}
    evidence['revision_report']['final_verdict'] = 'pass'
    evidence['targeted_revision']['verified_with_skill'] = skill_info()
    evidence['targeted_revision']['review_artifact'] = 'targeted-final-review.json'
    for resource in item['resources']['resources']:
        if resource.get('template_id'):
            resource['needs_review'] = False
            resource['status'] = 'reviewed'
    item['resources']['warnings'] = [text for text in item['resources'].get('warnings', []) if '仍有内容改进建议' not in text]
    # Fresh canonical records include corrected formulas and the explicitly marked code adaptation.
    item['resources']['resources'] = _canonical_resources(qmd) + [r for r in item['resources']['resources'] if r.get('template_id')]
    acceptance = QmdStore(MATERIALS)
    acceptance.put_qmd(SOURCE_ID, qmd)
    acceptance.put_resources(SOURCE_ID, item['resources'])
    job = acceptance.create_job(SOURCE_ID, 'qmd_to_resources', evidence['pipeline_version'])
    now = datetime.now(timezone.utc).isoformat()
    result = {'qmd': qmd.model_dump(mode='json'), 'qmd_text': serialize_qmd(qmd), 'blocks': _frontend_blocks(qmd),
        'resources': item['resources']['resources'], 'generation_evidence': evidence, 'dry_run': False,
        'head_revision_id': acceptance.get(SOURCE_ID)['head_revision_id'], 'resource_warnings': item['resources']['warnings']}
    origin = {'mode': 'verified_targeted_revision', 'original_generation_job': ORIGINAL_JOB,
        'candidate_sha256': final['candidate_sha256'], 'model': final['model'],
        'original_owner': item['owner_id'], 'original_tenant': item['tenant_id']}
    acceptance.update_job(job['job_id'], status='succeeded', stage='complete', progress=100,
        total_items=7, completed_items=7, result=result, provider=final['model'], dry_run=False,
        completed_at=now, pipeline_usage=final['usage'], provenance=origin)
    _attach_quality_gate(acceptance, job['job_id'])
    if not acceptance.job(job['job_id']).get('quality_gate', {}).get('passed'):
        raise RuntimeError('Targeted revision did not qualify for learning.')
    acceptance._write_json(FOLDER / 'accepted-job.json', acceptance.job(job['job_id']))
    acceptance_item = acceptance.get(SOURCE_ID)
    acceptance_item['preview_prerequisite_blocks'] = []
    (FOLDER / 'chapter8-sections-8.1-8.2.html').write_text(export_html(acceptance_item), encoding='utf-8')
    # Pause only this verified launcher process, and only with no active production tasks.
    pids = launcher.listening_pids(8000)
    if pids:
        record = launcher.read_json(launcher.STATE / 'runtime-8000.json')
        if not launcher.verified_runtime(record, pids):
            raise RuntimeError('Port 8000 does not belong to the verified project launcher.')
        launcher.save_json(launcher.STATE / 'restart-8000.json', {'token': record['token']})
        deadline = time.monotonic() + 40
        while launcher.listening_pids(8000) and time.monotonic() < deadline:
            time.sleep(.25)
        if launcher.listening_pids(8000):
            raise RuntimeError('Existing service has not stopped; no production data changed.')
    assert_idle()
    existing = read(ROOT / 'backend/data/materials/src_30d4402052744121a91ccffa225829d5.json')
    actor = SimpleNamespace(id=existing['owner_id'], tenant_id=existing['tenant_id'])
    # Verify this is the active teacher account already owning the user's chapter document.
    import sqlite3
    with sqlite3.connect(ROOT / 'backend/data/jinke.db') as db:
        member = db.execute('SELECT role,status FROM tenant_member WHERE id=? AND tenant_id=?', (actor.id,actor.tenant_id)).fetchone()
        assert member == ('teacher', 'active')
    production = QmdStore(ROOT / 'backend/data/materials')
    source = SourceDocument.model_validate(item['source']).model_copy(update={'source_document_id': 'src_' + uuid4().hex})
    qmd = qmd.model_copy(update={'source_document_version': source.source_document_id})
    production.add(source, Path(item['path']).read_bytes(), actor)
    target = production.get(source.source_document_id)
    target['confirmation'] = DirectoryConfirmation.model_validate(item['confirmation'])
    target['confirmed_qmd'] = qmd
    production.put_qmd(source.source_document_id, qmd)
    bundle = deepcopy(item['resources'])
    copied_evidence = bundle['generation_evidence']
    copied_evidence['design_blueprint']['source_document_version'] = source.source_document_id
    copied_evidence['verified_import'] = {**origin, 'acceptance_job_id': job['job_id'],
        'message': 'User-requested finished artifact imported into its teacher account; not a new paid generation or teacher approval.'}
    production.put_resources(source.source_document_id, bundle)
    target['providers'] = {'qmd_to_resources': 'verified-artifact-import'}
    target['dry_run'] = False
    production.persist(target)
    imported = production.create_job(source.source_document_id, 'qmd_to_resources', evidence['pipeline_version'])
    imported_result = {**deepcopy(result), 'qmd': qmd.model_dump(mode='json'), 'qmd_text': serialize_qmd(qmd),
        'blocks': _frontend_blocks(qmd), 'generation_evidence': copied_evidence,
        'head_revision_id': target['head_revision_id'], 'source_document_version_id': source.source_document_id}
    production.update_job(imported['job_id'], status='succeeded', stage='complete', stage_label='课件制作与验收完成',
        progress=100, total_items=7, completed_items=7, result=imported_result, provider='verified-artifact-import',
        dry_run=False, completed_at=now, provenance=copied_evidence['verified_import'])
    _attach_quality_gate(production, imported['job_id'])
    reuse = planning_examples(production.storage_dir, owner_id=actor.id, tenant_id=actor.tenant_id,
        query='网络 邻接矩阵 节点 ER WS BA', blocks=qmd.model_dump(mode='json')['blocks'])
    assert any(row.get('template') in {'network-structure-lab-v1','network-models-lab-v1'} for row in reuse)
    delivery = {'source_id': source.source_document_id, 'job_id': imported['job_id'], 'acceptance_job_id': job['job_id'],
        'course_title': qmd.chapter_title, 'status': target['state'], 'published': False,
        'learning': production.job(imported['job_id'])['design_learning_status'],
        'quality': production.job(imported['job_id'])['quality_gate'],
        'retrieved_case_ids': [row['case_id'] for row in reuse],
        'html': str(FOLDER / 'chapter8-sections-8.1-8.2.html')}
    production._write_json(FOLDER / 'delivery.json', delivery)
    print(json.dumps(delivery, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
