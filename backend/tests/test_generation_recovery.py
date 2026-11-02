import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core import AppError
from app.generation_recovery import diagnose, local_step, resume_interrupted
from app.narration_tts import AudioCache, TTSError, VoiceSettings
from app.qmd import QmdStore, GenerationJobRequest, _job_view
from test_qmd_api import workflow, uploaded, confirm  # noqa: F401


def test_local_render_recovers_without_recreating_remote_media(tmp_path):
    calls = []
    saves = []
    job = {"progress": {"stage": "合成视频"}}
    async def render():
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("文件被短暂占用")
        return {"output_path": "same-checkpoint.mp4"}
    result = asyncio.run(local_step(render, job=job, save=lambda j:saves.append(dict(j)), folder=tmp_path))
    assert result["output_path"] == "same-checkpoint.mp4" and len(calls) == 2
    assert len(job["recovery_attempts"]) == 1
    assert "复用" in job["recovery_attempts"][0]["action_taken"]


def test_permanent_audio_failure_is_not_retried_and_secrets_are_hidden(tmp_path):
    calls = []
    async def invalid():
        calls.append(1)
        raise AppError(503, "VIDEO_AUDIO_MISSING", "缺少音轨")
    with pytest.raises(AppError):
        asyncio.run(local_step(invalid, job={}, save=lambda j:None, folder=tmp_path))
    assert len(calls) == 1
    result = diagnose(RuntimeError("Insufficient balance api_key=sk-testSECRET https://example.org?token=secret"), "配音", tmp_path)
    assert result["code"] == "MODEL_INSUFFICIENT_BALANCE"
    assert "testSECRET" not in result["reason"] and "example.org" not in result["reason"]


@pytest.mark.parametrize("code,expected_calls", [("MODEL_RATE_LIMITED", 3), ("DSH_TIMEOUT", 1), ("MODEL_INSUFFICIENT_BALANCE", 1)])
def test_tts_retries_only_known_rejected_requests(tmp_path, code, expected_calls, monkeypatch):
    async def fast_sleep(seconds): pass
    monkeypatch.setattr("app.narration_tts.asyncio.sleep", fast_sleep)
    class Provider:
        name="dsh-bailian"
        model="test"
        count=0
        async def synthesize(self, text, voice):
            self.count+=1
            raise TTSError("服务返回失败", code)
    provider=Provider()
    with pytest.raises(TTSError):
        asyncio.run(AudioCache(tmp_path).ensure(provider, VoiceSettings("test"), "讲解"))
    assert provider.count==expected_calls


def test_restart_continues_frozen_course_once_and_never_overwrites_new_edit(workflow, monkeypatch):
    app, settings, factory = workflow
    client=factory();source,output=uploaded(client);confirm(client,source,output)
    store=app.state.qmd_store
    body=GenerationJobRequest(source_document_id=source,operation="word_to_qmd",dry_run=True)
    job=store.create_job(source,"word_to_qmd")
    store.update_job(job["job_id"],status="running",recovery_request=body.model_dump(mode="json"))
    app.state.qmd_store=QmdStore(store.storage_dir)
    calls=[]
    async def run(job, body, request, restored):
        calls.append(job["job_id"])
        restored.update_job(job["job_id"],status="succeeded")
    monkeypatch.setattr("app.qmd._run_generation",run)
    async def recover():
        await resume_interrupted(app)
        await asyncio.gather(*app.state.recovery_workers)
    asyncio.run(recover())
    assert calls==[job["job_id"]]
    resumed=app.state.qmd_store.job(job["job_id"])
    assert resumed["automatic_resumes"]==1
    assert "recovery_request" not in _job_view(resumed,settings)
    app.state.qmd_store.update_job(job["job_id"],status="running")
    app.state.qmd_store=QmdStore(store.storage_dir)
    asyncio.run(recover());assert len(calls)==1
    assert app.state.qmd_store.job(job["job_id"])["recovery_exhausted"]
    second=app.state.qmd_store.create_job(source,"word_to_qmd")
    app.state.qmd_store.update_job(second["job_id"],status="running",recovery_request=body.model_dump(mode="json"))
    app.state.qmd_store.new_revision(app.state.qmd_store.get(source),"teacher_edit")
    app.state.qmd_store=QmdStore(store.storage_dir)
    asyncio.run(recover());assert len(calls)==1
    assert app.state.qmd_store.job(second["job_id"])["error_code"]=="REVISION_CONFLICT"


def test_restart_resumes_only_fully_voiced_local_video(workflow, monkeypatch, tmp_path):
    from app.teaching_video import jobs, VideoJobs
    app, _, factory = workflow
    client=factory();source,output=uploaded(client);confirm(client,source,output)
    item=app.state.qmd_store.get(source)
    request=SimpleNamespace(app=app)
    store=jobs(request)
    audio_dir=tmp_path/'audio';audio_dir.mkdir()
    digest='b'*64;(audio_dir/f'{digest}.mp3').write_bytes(b'cached-audio')
    common={"owner_id":item['owner_id'],"tenant_id":item['tenant_id'],"source_document_id":source}
    for name in ('vjob_complete','vjob_unknown_remote'):
        store.save({**common,"job_id":name,"status":"running"})
    (store.directory/'vjob_complete'/'manifest.json').write_text(json.dumps({
        'audio_dir':str(audio_dir),'narration':{'scenes':[{'sentences':[{'audio_hash':digest}]}]}}),encoding='utf-8')
    app.state.teaching_video_jobs=VideoJobs(store.directory)
    calls=[]
    async def render(store,job,media):
        calls.append(job['job_id']);job.update(status='succeeded');store.save(job)
    monkeypatch.setattr('app.teaching_video.run_job',render)
    async def recover():
        await resume_interrupted(app)
        await asyncio.gather(*app.state.recovery_workers)
    asyncio.run(recover())
    assert calls==['vjob_complete']
    assert app.state.teaching_video_jobs.items['vjob_unknown_remote']['status']=='failed'
