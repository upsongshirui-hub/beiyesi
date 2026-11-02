"""Produce the user's two selected sections through the real authoring pipeline."""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
FOLDER = ROOT / 'artifacts/chapter8-acceptance-20261018'

async def main(args):
    import start_platform
    from app.config import Settings
    from app.qmd import SourceDocument, DirectoryConfirmation, QmdStore, GenerationJobRequest, build_qmd, _run_generation
    from app.lesson_export import export_html
    source = SourceDocument.model_validate_json((FOLDER / 'parsed-source.json').read_text(encoding='utf-8'))
    raw = Path('C:/Users/Lenovo/Desktop/第8章_经济网络分析与系统性风险.docx').read_bytes()
    # Reuse this isolated teacher's genuinely verified cases, never borrow another owner's cases.
    store = QmdStore(ROOT / 'artifacts/authoring-upgrade-20261018/live/materials')
    actor = SimpleNamespace(id='reference-acceptance-teacher', tenant_id='reference-acceptance-school')
    source_id = source.source_document_id
    old = FOLDER / 'generation-result.json'
    if old.exists() and not (args.refine or args.resume):
        raise RuntimeError('A prior run exists. Inspect it before explicitly refining; do not duplicate paid generation.')
    if not (args.refine or args.resume):
        store.add(source, raw, actor)
        confirm = DirectoryConfirmation(selected_node_ids=['src_p_46','src_p_109'],include_full_text=False,
            course_title='经济网络分析与系统性风险', chapter_title='第8章 · 8.1—8.2 网络视角与基本概念',
            audience='本科经济数据挖掘课程')
        qmd = store.confirm(source_id, confirm)
        # The source omits a top-level 8.3 heading. End explicitly before its introduction (p218).
        start = next(i for i,b in enumerate(source.blocks) if b.block_id=='src_p_46')
        end = next(i for i,b in enumerate(source.blocks) if b.block_id=='src_p_218')
        selected = {b.block_id for b in source.blocks[start:end]}
        qmd.blocks = [b for b in qmd.blocks if b.block_id in selected]
        assert qmd.blocks[0].block_id == 'src_p_46'
        assert not any(b.block_id=='src_p_219' for b in qmd.blocks)
        store.put_qmd(source_id,qmd)
        (FOLDER/'scope.json').write_text(json.dumps({'source_sha256':source.source_sha256,
            'sections':['8.1','8.2'],'first_block':qmd.blocks[0].block_id,'last_block':qmd.blocks[-1].block_id,
            'blocks':len(qmd.blocks),'excluded_from':'src_p_218','reason':'Original source lacks the top-level 8.3 heading.'},ensure_ascii=False,indent=2),encoding='utf-8')
    requirements = '''只制作教材8.1、8.2，正文、原图表、原公式和原代码保留。设计约5至7项互不重复的活动，按实际内容取舍，不为数量凑数。8.1通过带解析的情境判断理解系统性风险与网络视角，不拿SIR或结构删点冒充金融损失计算。8.2至少包含邻接矩阵增删边与图同步实验、核心/桥节点结构移除实验、可切换ER/WS/BA的网络模型参数实验；适合处可加原文数据图表比较与概念检验。网络执行器支持n/edges/model/probability/neighbors/attachment/seed/removed_node，节点从0编号，控件和读数以注册契约为准。网络结构模板只用manual，网络模型模板只用er/ws/ba。原文NetworkX代码完整保留为代码单元，生成活动不用重复粘代码。无向无权教学模拟必须标明，结构连通性变化不能声称量化了违约损失。单次BA样本不证明幂律，路径长度仅在最大连通分量计算。每项说明分短段：问题、1至3个操作、可观测结果、解释；避免整屏长文字。借鉴第四章的实验验证和第七章的控件—图形—反馈设计，根据本教材迁移，不能硬套旧SIR模板。所有活动有真实参数变化验算。'''
    body = GenerationJobRequest(source_document_id=source_id,operation='qmd_to_resources',dry_run=False,
        preset_id='undergrad-intro',authoring_requirements=requirements,refine_existing=args.refine,
        refinement_request='修复全部审核意见，按真实控件与计算结果压缩说明；保留当前活动的有效部分。' if args.refine else '')
    resume_seed=None
    if args.resume:
        previous=json.loads(old.read_text(encoding='utf-8'))
        assert previous['status']=='failed' and not previous.get('result')
        plan=json.loads((store.storage_dir/f"pipeline_{previous['job_id']}_planning.json").read_text(encoding='utf-8'))['payload']
        # Review the already completed model plans: two context chunks duplicated three activities.
        duplicate_ids={'bridge-node-removal-p1','network-metrics-quiz-p1','network-models-compare-p1','net-edit-matrix-p2'}
        plan['items']=[item for item in plan['items'] if item['item_id'] not in duplicate_ids]
        qmd=store.get(source_id)['qmd']
        for block in qmd.blocks:
            if block.block_id=='src_p_217' and isinstance(block.content,str):
                block.content=block.content.split(' ## 8.3 ',1)[0]
                block.origin='teacher'  # Explicit scope correction, not untouched source text.
        store.put_qmd(source_id,qmd)
        from app.lesson_pipeline import validate_blueprint
        assert not validate_blueprint(plan,qmd), validate_blueprint(plan,qmd)
        resume_seed={'resources':[],'generation_evidence':{'design_blueprint':plan}}
        provenance={'previous_job_id':previous['job_id'],'removed_duplicate_items':sorted(duplicate_ids),
            'scope_correction':'Removed trailing 8.3 heading joined to source paragraph 217; source DOCX is unchanged.',
            'mode':'agent-reviewed merge of real model planning checkpoints; drafting and content review remain model executed'}
        store._write_json(FOLDER/'resume-provenance.json',provenance)
        store._write_json(FOLDER/(previous['job_id']+'-failed.json'),previous)
    job = store.create_job(source_id,body.operation,body.pipeline_version)
    if resume_seed:
        store.update_job(job['job_id'],refinement_seed=resume_seed,resumed_planning_from=provenance)
    if args.refine:
        from copy import deepcopy
        store.update_job(job['job_id'],refinement_seed=deepcopy(store.get(source_id)['resources']))
    request=SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=Settings(qmd_storage_dir=str(store.storage_dir)))))
    print(json.dumps({'started':job['job_id'],'source_id':source_id,'blocks':len(store.get(source_id)['qmd'].blocks)},ensure_ascii=False),flush=True)
    result = await _run_generation(job,body,request,store)
    store._write_json(old,result)
    item=store.get(source_id)
    if item.get('resources'):
        item['preview_prerequisite_blocks']=[]
        (FOLDER/'chapter8-sections-8.1-8.2.html').write_text(export_html(item),encoding='utf-8')
    evidence=(result.get('result') or {}).get('generation_evidence') or {}
    summary={k:result.get(k) for k in ('job_id','status','stage','error_code','error_message','quality_gate')}
    summary.update(source_id=source_id,review=evidence.get('final_review_report'),delivery=evidence.get('delivery'),
        design_learning=evidence.get('design_learning'),learning_references=evidence.get('learning_references'),
        resources=[{k:r.get(k) for k in ('id','title','template_id','source_block_id')} for r in (result.get('result') or {}).get('resources',[]) if r.get('template_id')])
    store._write_json(FOLDER/'generation-summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    if result['status']!='succeeded': raise RuntimeError(result.get('error_message'))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--refine',action='store_true')
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    if not args.live: parser.error('--live is required to invoke the configured models')
    asyncio.run(main(args))
