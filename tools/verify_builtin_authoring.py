"""Explicit live acceptance: supplied reference -> generation -> verified reuse.

Keeps all data in artifacts; never publishes or edits a teacher's course.
"""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


class ReferenceSection(HTMLParser):
    def __init__(self, anchor):
        super().__init__()
        self.anchor = anchor
        self.active = self.started = False
        self.tag = None
        self.text = []
        self.blocks = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'h3':
            self.active = attrs.get('id') == self.anchor
        if not self.active:
            return
        if tag == 'h4':
            self.started = True
        if tag == 'div' and (self.skip or set(attrs.get('class', '').split()) & {'demo', 'person'}):
            self.skip += 1
        if tag == 'br' and self.tag:
            self.text.append('\n')
        capture = tag in {'p', 'li', 'h4'} or tag == 'div' and 'fml' in attrs.get('class', '').split()
        if self.started and not self.skip and capture and self.tag is None:
            self.tag, self.text = tag, []

    def handle_data(self, data):
        if self.active and self.tag and not self.skip:
            self.text.append(data)

    def handle_endtag(self, tag):
        if self.active and tag == self.tag:
            text = ''.join(self.text).strip()
            if text:
                self.blocks.append((self.tag, text))
            self.tag = None
        if self.active and tag == 'div' and self.skip:
            self.skip -= 1


async def run(args):
    import start_platform  # load configured credentials without displaying them
    from app.config import Settings
    from app.qmd import SourceDocument, QmdBlock, QmdDocument, QmdStore, GenerationJobRequest, _run_generation
    from app.lesson_export import export_html
    from app.authoring_cases import search_cases

    folder = ROOT / 'artifacts/authoring-upgrade-20261018/live'
    folder.mkdir(parents=True, exist_ok=True)
    store = QmdStore(folder / 'materials')
    settings = Settings(qmd_storage_dir=str(store.storage_dir))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))
    actor = SimpleNamespace(id='reference-acceptance-teacher', tenant_id='reference-acceptance-school')
    reference = ROOT / 'artifacts/authoring-upgrade-20261018/references/chapter7.html'
    parser = ReferenceSection('s713')
    parser.feed(reference.read_text(encoding='utf-8'))
    assert parser.blocks and any('SIR' in t for _, t in parser.blocks)
    source_blocks = [('h4', '叙事的传播机制：SIR')] + parser.blocks
    transfer_blocks = [('h4', '校园消息的扩散与退出传播'),
        ('p', '用SIR模型分析校园消息。S是尚未听到消息的人，I是正在转述的人，R是停止转述的人。固定总人数，假设均匀混合，不考虑出生、迁入或重复传播。'),
        ('p', '传播率β表示接触传播的速率，恢复率γ表示退出传播的速率。每步新增传播者取决于βSI/N，退出量取决于γI。三组人数相加保持为N。'),
        ('p', '先预测降低β是否会降低传播峰值，再保持其他参数不变进行对比。初期增长取决于βS/N与γ之差；β/γ大于1本身不能忽略初始易感比例。观察窗口有限，末日数量不代表无限时间的最终数量。') ]
    jobs = [('reference-sir', '第七章参考内容：叙事传播', source_blocks, 'source'),
            ('transfer-sir', '校园消息：变化的传播条件', transfer_blocks, 'teacher')]
    if args.only == 'reference-text':
        text_parser = ReferenceSection('s731')
        text_parser.feed(reference.read_text(encoding='utf-8'))
        jobs = [('reference-text', '第七章参考内容：中文分词',
                 [('h4', '中文分词与词典歧义')] + text_parser.blocks, 'source')]
    if args.only == 'reuse-sir':
        assert search_cases(store.storage_dir, owner_id=actor.id, tenant_id=actor.tenant_id), 'A genuinely verified prior course is required'
        jobs = [('reuse-sir', '科学知识分享：退出传播与传播阈值', [
            ('h4', '分享意愿与停止转述'),
            ('p', '把科普知识分享简化为SIR教学模型。S为尚未听到的人，I为正在分享的人，R为已经停止分享的人。总人数固定，人群均匀混合，退出后不再进入传播。'),
            ('p', '每单位时间，新增分享者为βSI/N，退出者为γI。R₀=β/γ，初期增长条件为βS(0)/N>γ，因此不能只看R₀是否大于1而忽略易感比例。'),
            ('p', '问题：保持传播率和初值不变，增加退出率会如何改变峰值和回落过程？先预测，再单独改变γ，观察人数比例曲线及峰值。第0天峰值表示开始即下降，观察窗口末端最高表示窗口可能尚未覆盖真实峰值。模拟不描述真实社交网络结构，也不是对现实人群的实证估计。')], 'teacher')]
    if args.only:
        jobs = [job for job in jobs if job[0] == args.only]
    summaries = []
    for slug, title, texts, origin in jobs:
        completed = folder / (slug + '.json')
        if completed.exists() and not args.rerun and not args.refine:
            result = json.loads(completed.read_text(encoding='utf-8'))
            if result.get('status') == 'succeeded':
                print(json.dumps({'reuse_completed_acceptance': slug}, ensure_ascii=False), flush=True)
                continue
        raw = json.dumps(texts, ensure_ascii=False).encode('utf-8')
        digest = hashlib.sha256(raw).hexdigest()
        source_id = 'src_' + slug.replace('-', '_')
        source = SourceDocument(source_document_id=source_id, filename=title + '.txt', media_type='text/plain',
            source_sha256=digest, file_bytes=len(raw), parsed_at=datetime.now(timezone.utc).isoformat())
        if not args.refine:
            store.add(source, raw, actor)
        blocks = [QmdBlock(block_id=f'{slug}_{i:03d}', block_type='heading' if tag == 'h4' else 'paragraph',
                    content=text, heading_level=2 if tag == 'h4' else None,
                    source_anchor=[f'chapter7:s713:{i}' if origin == 'source' else f'acceptance:adaptation:{i}'], origin=origin)
                  for i, (tag, text) in enumerate(texts)]
        qmd = QmdDocument(source_document_version=source_id, course_title='参考课件内置学习验收', chapter_title=title, blocks=blocks)
        if not args.refine:
            store.put_qmd(source_id, qmd)
        else:
            qmd = store.get(source_id)['qmd']
        requirements = '本次只制作一个真正可操作的SIR实验，围绕传播率与恢复率、峰值与守恒组织短说明和操作反馈。不额外增加测验或重复实验；原文完整保留。遵循实际模板参数、时间步和观察窗口，不能假装有未实现的对比控件。教学模拟数据明确标识。'
        if slug == 'reference-text':
            requirements = '本次只制作一个中文分词交互实验，通过修改输入与词典观察歧义、DAG路径和切分结果。说明平台执行器与完整jieba的边界，不冒称支持HMM新词识别。不要额外测验或凑数；正文保留，短说明紧邻操作。'
        body = GenerationJobRequest(source_document_id=source_id, operation='qmd_to_resources', dry_run=False,
            preset_id='undergrad-intro', authoring_requirements=requirements, refine_existing=args.refine,
            refinement_request='解决保存课件的全部剩余审核问题。压缩重复说明，实际未提供的读数不能要求学生读取；以真实控件和结果为准。' if args.refine else '')
        job = store.create_job(source_id, body.operation, body.pipeline_version)
        if args.refine:
            from copy import deepcopy
            store.update_job(job['job_id'], refinement_seed=deepcopy(store.get(source_id)['resources']))
        print(json.dumps({'started': slug, 'job_id': job['job_id'], 'blocks': len(blocks), 'source_sha256': digest}, ensure_ascii=False), flush=True)
        result = await _run_generation(job, body, request, store)
        store._write_json(completed, result)
        bundle = (result.get('result') or {})
        evidence = bundle.get('generation_evidence') or {}
        if result.get('status') == 'succeeded':
            (folder / (slug + '.html')).write_text(export_html(store.get(source_id)), encoding='utf-8')
        summary = {'slug': slug, 'job_id': job['job_id'], 'status': result['status'],
            'error_code': result.get('error_code'), 'error_message': result.get('error_message'),
            'review': evidence.get('final_review_report'), 'delivery': evidence.get('delivery'),
            'quality_gate': result.get('quality_gate'), 'design_learning': evidence.get('design_learning'),
            'learning_references': evidence.get('learning_references'),
            'cases': len(search_cases(store.storage_dir, owner_id=actor.id, tenant_id=actor.tenant_id)),
            'resources': [{k:r.get(k) for k in ('id','title','template_id','blueprint_item_id')} for r in bundle.get('resources', []) if r.get('template_id')]}
        summaries.append(summary)
        store._write_json(folder / (slug + '-summary.json'), summary)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        if result['status'] != 'succeeded':
            raise RuntimeError(f'{slug}: {result.get("error_code")}')
        if slug == 'reuse-sir':
            assert evidence.get('learning_references'), 'Next production must consume a verified learned design'
    return summaries


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--only', choices=['reference-sir', 'transfer-sir', 'reference-text', 'reuse-sir'])
    parser.add_argument('--rerun', action='store_true')
    parser.add_argument('--refine', action='store_true')
    args = parser.parse_args()
    if not args.live:
        parser.error('--live is required to call the configured model')
    asyncio.run(run(args))
