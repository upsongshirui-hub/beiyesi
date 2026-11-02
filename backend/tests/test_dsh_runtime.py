"""DSH routing and cancellation contracts; no network or paid model calls."""
import asyncio
import json
from types import SimpleNamespace

import pytest
from app import dsh_runtime, model_providers, mcp_client
from app.core import AppError
from app.qmd import ProviderError
from app.narration_tts import DshSpeechProvider, VoiceSettings


def test_dsh_uses_its_configuration_without_legacy_api_keys(monkeypatch):
    monkeypatch.setenv('JINKE_MODEL_TRANSPORT', 'dsh')
    status = {'installed': True, 'configured': True, 'configuration_readable': True,
              'model': 'deepseek-flash', 'provider': 'deepseek-official', 'config_fingerprint': 'one'}
    monkeypatch.setattr(dsh_runtime, 'inspect_runtime', lambda: status)
    source = model_providers.text_provider(SimpleNamespace(openai_api_key=None))
    draft = model_providers.draft_provider(SimpleNamespace(deepseek_api_key=None))
    assert isinstance(source, dsh_runtime.DshProvider)
    assert source.model == draft.model == 'deepseek-flash'
    assert model_providers.clone(source).base_url == source.base_url
    assert model_providers.transport_status()['ready'] is True


def test_unknown_transports_fail_instead_of_using_api(monkeypatch):
    monkeypatch.setenv('JINKE_MODEL_TRANSPORT', 'typo')
    monkeypatch.setenv('JINKE_TOOL_TRANSPORT', 'typo')
    with pytest.raises(AppError): model_providers.model_transport()
    with pytest.raises(AppError): mcp_client.transport()


def test_dsh_tools_are_dispatched_through_the_sdk(monkeypatch):
    monkeypatch.setenv('JINKE_TOOL_TRANSPORT', 'dsh')
    seen = []
    monkeypatch.setattr(dsh_runtime, 'call_tool', lambda *a, **kw: seen.append((a, kw)) or {'task_id': 'existing'})
    assert mcp_client.call_tool('video_server.mjs', 'video_status', {'task_id': 'existing'}) == {'task_id': 'existing'}
    assert seen[0][0][1] == 'video_status'


def test_timeout_stops_owned_process_and_is_not_retryable(monkeypatch):
    class Process:
        returncode = None
        async def communicate(self, data):
            await asyncio.sleep(60)
    process, stopped = Process(), []
    async def create(*a, **kw): return process
    async def stop(p): stopped.append(p)
    monkeypatch.setattr(dsh_runtime.asyncio, 'create_subprocess_exec', create)
    monkeypatch.setattr(dsh_runtime, '_stop', stop)
    real_wait = asyncio.wait_for
    monkeypatch.setattr(dsh_runtime.asyncio, 'wait_for', lambda future, timeout: real_wait(future, .01))
    with pytest.raises(ProviderError) as exc:
        asyncio.run(dsh_runtime.run({'operation': 'tool'}, timeout=.01))
    assert exc.value.code == 'DSH_TIMEOUT'
    assert exc.value.retryable is False
    assert stopped == [process]


def test_speech_uses_cli_result_and_does_not_fabricate_timestamps(monkeypatch):
    seen = []
    async def run(request, **kw):
        seen.append(request)
        return {'result': {'audio_base64': 'SUQz'}}
    monkeypatch.setattr(dsh_runtime, 'run', run)
    provider = DshSpeechProvider('cosyvoice-v2', 'longxiaochun_v2')
    assert asyncio.run(provider.synthesize('lesson', VoiceSettings('longxiaochun_v2'))) == b'ID3'
    assert seen[0]['tool'] == 'synthesize_audio'
    assert not hasattr(provider, 'synthesize_with_words')
    assert provider.voices[0]['id'] == 'longxiaochun_v2'


def test_insufficient_balance_is_actionable_and_not_retried(monkeypatch):
    class Process:
        returncode = 1
        async def communicate(self, data):
            return b'{"error":{"code":"DSH_RUN_FAILED","message":"Insufficient Balance (request_id: fixture)"}}', b''
    async def create(*args, **kwargs): return Process()
    monkeypatch.setattr(dsh_runtime.asyncio, 'create_subprocess_exec', create)
    with pytest.raises(ProviderError) as exc:
        asyncio.run(dsh_runtime.run({'operation':'generate'}))
    assert exc.value.code == 'MODEL_INSUFFICIENT_BALANCE'
    assert exc.value.retryable is False
    assert '核对该账号计费状态' in str(exc.value) and '已保存内容不会丢失' in str(exc.value)


@pytest.mark.parametrize('operation,retryable',[('generate',True),('tool',False)])
def test_generic_transport_failure_retries_only_text_generation(monkeypatch,operation,retryable):
    class Process:
        returncode=1
        async def communicate(self,data):
            return b'{"error":{"code":"TRANSPORT","message":"Provider connection interrupted"}}',b''
    async def create(*args,**kwargs): return Process()
    monkeypatch.setattr(dsh_runtime.asyncio,'create_subprocess_exec',create)
    with pytest.raises(ProviderError) as exc:
        asyncio.run(dsh_runtime.run({'operation':operation}))
    assert exc.value.retryable is retryable


def test_missing_plugin_diagnostics_reach_saved_failure_without_credentials(monkeypatch):
    from app.generation_recovery import record_failure
    class Process:
        returncode = 1
        async def communicate(self, data):
            return json.dumps({"error": {"code": "DSH_DEPENDENCY_MISSING",
                "message": "缺少 @deepseek-ai/cordis-plugin-group",
                "diagnostics": ["Cannot find package '@deepseek-ai/cordis-plugin-group'",
                                "api_key=sk-testSECRET"]}}).encode(), b''
    async def create(*args, **kwargs): return Process()
    monkeypatch.setattr(dsh_runtime.asyncio, 'create_subprocess_exec', create)
    with pytest.raises(ProviderError) as exc:
        asyncio.run(dsh_runtime.run({'operation': 'generate'}))
    job = {"progress": {"stage": "编写脚本"}}
    record_failure(job, exc.value)
    assert job['error_code'] == 'DSH_DEPENDENCY_MISSING'
    assert 'cordis-plugin-group' in job['error_details']['diagnostics'][0]
    assert 'testSECRET' not in json.dumps(job)
