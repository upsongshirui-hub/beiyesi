"""Dedicated worker orchestration; no automatic replay of interrupted work."""
import asyncio
import json
import logging
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from .core import AppError
from .generation_queue import ACTIVE, LeaseLost, lease_context

logger = logging.getLogger(__name__)


async def reap_loop(repository, interval=5):
    while True:
        await asyncio.to_thread(repository.reap_expired)
        await asyncio.sleep(interval)


class GenerationWorker:
    def __init__(self, app, worker_id, *, lease_seconds=60, poll_seconds=1):
        self.app, self.worker_id = app, worker_id
        self.repository = app.state.generation_repository
        if self.repository is None:
            raise ValueError('Dedicated worker requires JINKE_GENERATION_EXECUTION=worker')
        if lease_seconds < 15 or not 0 < poll_seconds <= lease_seconds/3:
            raise ValueError('Worker lease must be >=15s and poll interval <= lease/3')
        self.lease_seconds, self.poll_seconds = lease_seconds, poll_seconds
        self.stop = asyncio.Event()
        self.roots = [app.state.word_authoring_store.root, app.state.teaching_video_jobs.directory]

    def validate(self, claim):
        from .models import TenantMember
        from .qmd import QmdStore
        job = claim['job']
        with self.app.state.session_factory() as db:
            member = db.scalar(select(TenantMember).where(TenantMember.id == job.get('owner_id'),
                TenantMember.tenant_id == job.get('tenant_id'), TenantMember.status == 'active'))
            if not (member and member.role in {'teacher', 'admin'} and member.user.status == 'active'
                    and not member.user.must_set_password):
                raise AppError(403, 'GENERATION_ACCOUNT_UNAVAILABLE', '任务创建者的账号已停用或无制作权限')
            actor = SimpleNamespace(id=member.id, tenant_id=member.tenant_id)
        # Refresh metadata per job without importing JSON or recovering legacy jobs.
        root = self.app.state.settings.qmd_storage_dir
        documents = getattr(self.app.state, 'document_repository', None)
        self.app.state.qmd_store = QmdStore(root, load_jobs=False,
            collection=documents.bind(root, 'materials') if documents else None)
        source_id = job.get('source_document_id')
        if source_id:
            item = self.app.state.qmd_store.owned(source_id, actor)
        if claim['family'] == 'word':
            from .word_authoring import _effective_source, _digest, word_context_digest
            folder = Path(claim['root']) / job['job_id']
            context = json.loads((folder/'input/context.json').read_text(encoding='utf-8'))
            signature = word_context_digest(context, (folder/'input/rules_v12.md').read_bytes())
            confirmation = item.get('confirmation')
            if (signature != job['context_sha256'] or context.get('generation_scope') != job.get('generation_scope')
                or _digest(folder/'input/source.docx') != job['input_word_sha256']
                or _effective_source(item).source_sha256 != job['source_sha256']
                or item.get('head_revision_id') != job.get('input_revision_id')
                or confirmation is None or context['confirmation'] != confirmation.model_dump(mode='json')):
                raise AppError(409, 'WORD_JOB_CONTEXT_CHANGED', '教材、章节范围或课程版本已变化，请核对后重新提交')
        elif claim['family'] == 'video':
            folder = Path(claim['root']) / job['job_id']
            if job.get('kind') in {'on-demand', 'on_demand'}:
                data = json.loads((folder/'brief.json').read_text(encoding='utf-8'))
                reference = data['brief'].get('reference_source_id')
                if reference:
                    self.app.state.qmd_store.owned(reference, actor)
            elif job.get('kind') == 'lesson_video':
                manifest = json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
                from .narration import _section_entries
                snapshot = manifest['narration']
                entry = next((entry for entry in _section_entries(item)
                              if entry['section_block_id'] == snapshot['section_block_id']), None)
                if not entry or entry['fingerprint'] != snapshot['content_fingerprint']:
                    raise AppError(409, 'VIDEO_NARRATION_STALE', '小节内容已变化，请先复核讲解再制作视频')
            elif job.get('kind') != 'remote_video':
                raise AppError(422, 'GENERATION_KIND_UNKNOWN', '无法识别的视频任务类型')
        else:
            raise AppError(422, 'GENERATION_KIND_UNKNOWN', '无法识别的任务类型')

    async def dispatch(self, claim):
        job = claim['job']
        if claim['family'] == 'word':
            from .word_authoring import _execute
            await _execute(self.app.state.word_authoring_store, job)
        elif job.get('kind') == 'remote_video':
            from .remote_video import run_job
            await run_job(self.app.state.teaching_video_jobs, job, self.app)
        elif job.get('kind') in {'on-demand', 'on_demand'}:
            from .video_authoring import produce
            await produce(SimpleNamespace(app=self.app), self.app.state.teaching_video_jobs, job)
        else:
            from .teaching_video import run_job
            await run_job(self.app.state.teaching_video_jobs, job, self.app.state.media_store)

    async def execute(self, claim):
        context = lease_context.set((claim['job_id'], claim['token']))
        job = claim['job']
        interrupted = False
        unconfirmed = False
        runner = None
        try:
            await asyncio.to_thread(self.validate, claim)
            runner = asyncio.create_task(self.dispatch(claim))
            shutdown_at = None
            while not runner.done():
                await asyncio.to_thread(self.repository.renew, claim, self.lease_seconds)
                await asyncio.to_thread(self.repository.heartbeat, self.worker_id)
                current = await asyncio.to_thread(self.repository.get, claim['job_id'])
                for key in ('cancel_requested', 'pause_requested'):
                    if current.get(key):
                        job[key] = True
                if self.stop.is_set():
                    interrupted = True
                    job['shutdown_requested'] = True
                    shutdown_at = shutdown_at or asyncio.get_running_loop().time()
                stopping = job.get('cancel_requested') or job.get('pause_requested') or interrupted
                if stopping:
                    if claim['family'] == 'word':
                        runner.cancel()
                    else:
                        # Let a remote submission return its task id. Cancelling
                        # asyncio.to_thread does not stop the provider request.
                        job['cancel_requested'] = True
                        from .teaching_video import _touch_cancel_flag
                        _touch_cancel_flag(self.app.state.teaching_video_jobs, job)
                        if shutdown_at and asyncio.get_running_loop().time()-shutdown_at > 20:
                            unconfirmed = True
                            runner.cancel()
                await asyncio.wait({runner}, timeout=self.poll_seconds)
            await runner
        except asyncio.CancelledError:
            interrupted = True
            unconfirmed = claim['family'] == 'video'
        except LeaseLost:
            interrupted = True
            logger.warning('Worker lease lost: %s', claim['job_id'])
        except Exception as exc:
            # Validation happens before calling a provider. Retain an actionable
            # reason while never reporting a failed claim as completed output.
            interrupted = False
            job.update(status='failed', error_code=getattr(exc, 'code', 'GENERATION_WORKER_FAILED'),
                       error_message=getattr(exc, 'message', '执行器异常，成果已保留'),
                       error=getattr(exc, 'message', '执行器异常，成果已保留'))
            self.repository.save(claim['family'], claim['root'], job)
        finally:
            if runner and not runner.done():
                if claim['family'] == 'video':
                    interrupted = unconfirmed = True
                runner.cancel()
                await asyncio.gather(runner, return_exceptions=True)
            try:
                await asyncio.to_thread(self.repository.finish, claim, interrupted=interrupted, unconfirmed=unconfirmed)
            except LeaseLost:
                pass
            lease_context.reset(context)

    async def run_once(self):
        await asyncio.to_thread(self.repository.reap_expired)
        await asyncio.to_thread(self.repository.heartbeat, self.worker_id)
        claim = await asyncio.to_thread(self.repository.claim, self.worker_id, self.roots, self.lease_seconds)
        if claim:
            await self.execute(claim)
        return bool(claim)

    async def run(self):
        while not self.stop.is_set():
            if not await self.run_once():
                try:
                    await asyncio.wait_for(self.stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
