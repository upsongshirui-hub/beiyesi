"""Opt-in paid DSH refinement of one real saved resource, in isolated storage."""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--draft', type=Path, required=True)
    args = parser.parse_args()
    folder = ROOT / 'artifacts' / datetime.now().strftime('course-refinement-%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    for line in (ROOT / 'backend/.env').read_text(encoding='utf-8-sig').splitlines():
        if line.strip() and not line.lstrip().startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip(chr(34)+chr(39)))
    os.environ.update(JINKE_MODEL_TRANSPORT='dsh', QMD_STORAGE_DIR=str(folder/'materials'),
                      DATABASE_URL='sqlite:///'+(folder/'isolated.db').as_posix(),
                      MEDIA_STORAGE_DIR=str(folder/'media'), OCR_QUEUE_DIR=str(folder/'ocr'))
    from app.config import Settings
    from app.qmd import QmdDocument, QmdStore, SourceDocument, GenerationJobRequest
    from app.lesson_pipeline import run_lesson_pipeline, validate_blueprint, validate_implementation
    payload = json.loads(args.draft.read_text(encoding='utf-8'))
    original = json.loads((ROOT/'backend/data/materials'/(payload['source_document_id']+'.json')).read_text(encoding='utf-8'))
    seed = deepcopy(payload['bundle'])
    plan = seed['generation_evidence']['design_blueprint']
    gap = plan['capability_gaps'][0]
    design = next(row for row in plan['items'] if row['item_id']=='ch8-02')
    resource = next(row for row in seed['resources'] if row.get('blueprint_item_id')==design['item_id'])
    plan['items'] = [design]
    plan['capability_gaps'] = [gap]
    seed['resources'] = [resource]
    prior = seed['generation_evidence'].get('final_review_report', {})
    prior['issues'] = [row for row in prior.get('issues', []) if row.get('item_id')==design['item_id']]
    seed['generation_evidence']['final_review_report'] = prior
    refs = set(gap['source_block_ids']+design['source_block_ids'])
    qmd = QmdDocument.model_validate(payload['qmd'])
    qmd = qmd.model_copy(update={'blocks':[block for block in qmd.blocks if block.block_id in refs]})
    assert not validate_blueprint(plan,qmd)
    assert not validate_implementation({'resources':[resource]},qmd,[design])
    source_id = 'src_'+uuid4().hex
    source = SourceDocument.model_validate(original['source']).model_copy(update={'source_document_id':source_id})
    store = QmdStore(folder/'materials')
    store.add(source,b'isolated saved-source refinement fixture')
    store.put_qmd(source_id,qmd)
    store.put_resources(source_id,seed)
    head = store.get(source_id)['head_revision_id']
    job = store.create_job(source_id,'qmd_to_resources','design-review-v1')
    job['refinement_seed'] = seed
    body = GenerationJobRequest(operation='qmd_to_resources',refine_existing=True,focus_gap_index=0,
        expected_head_revision_id=head,preset_id='undergrad-intro',
        refinement_request='保留这张正确的共同持有图；面向本科生，补充独立资产与重叠资产、固定资本与固定个体违约概率两种规则的比较，最多新增一套条件违约概率辨析题。不要伪造蒙特卡洛结果，不要求教师提供算法。')
    report = {'isolated':True,'original_unchanged':True,'source_blocks':sorted(refs),'status':'running'}
    (folder/'before.json').write_text(json.dumps(seed,ensure_ascii=False,indent=2),encoding='utf-8')
    update = store.update_job
    last_stage = [None]
    def progress(job_id, **values):
        if values.get('stage_label') and values['stage_label'] != last_stage[0]:
            last_stage[0] = values['stage_label']
            print(last_stage[0],flush=True)
        return update(job_id,**values)
    store.update_job = progress
    try:
        result = asyncio.run(run_lesson_pipeline(qmd=qmd,body=body,settings=Settings(),store=store,job=job))
        store.put_resources(source_id,result,expected=head)
        evidence = result['generation_evidence']
        assert evidence['execution_report']['passed']
        assert evidence['revision_report']['performed']
        assert len(evidence['gap_resolution']['actions'])==1
        assert evidence['delivery']['teacher_confirmation_required_for_editing'] is False
        assert store.get(source_id)['head_revision_id'] != head
        assert store.get(source_id)['resources']==result
        (folder/'after.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        report.update(status='passed',delivery=evidence['delivery'],final_review=evidence['final_review_report'],
                      actions=evidence['gap_resolution']['actions'],new_revision_saved=True,
                      planned_resources=len(evidence['design_blueprint']['items']),
                      stages=evidence['stage_evidence'],usage=job.get('pipeline_usage',[]))
    except Exception as exc:
        report.update(status='failed',error=str(exc))
        raise
    finally:
        (folder/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'status':report['status'],'report':str(folder/'report.json')},ensure_ascii=False),flush=True)

if __name__ == '__main__':
    main()
