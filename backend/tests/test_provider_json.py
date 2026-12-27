"""供应商返回文本的 JSON 提取加固（T7.4-S8）。

实测发现：同一个网关下**不同模型行为不同**——`qwen3.8-max` 在 `/responses` 上会把 JSON
包进 ```json 代码围栏（**即便请求了 `strict: true` 的 JSON Schema**），而
`qwen3-max` / `deepseek-v4-pro` / `glm-5.3` 都是裸 JSON。

结论："严格 schema"只能当**尽力而为**，不能当保证。所以两个适配器统一走
`_loads_json_object()`：先剥围栏，剥不掉才报错。
"""
import asyncio
import json

import pytest

from app.qmd import DeepSeekProvider, ProviderError, _loads_json_object


def test_bare_json_and_fenced_json_both_parse():
    assert _loads_json_object('{"a": 1}') == {"a": 1}
    assert _loads_json_object('  {"a": 1}  ') == {"a": 1}
    # 百炼 qwen3.8-max 的实际返回形状
    assert _loads_json_object('```json\n{"verdict":"pass","score":100}\n```') == {"verdict": "pass", "score": 100}
    assert _loads_json_object('```\n{"a": 1}\n```') == {"a": 1}
    assert _loads_json_object('```JSON\n{"a": 1}\n```') == {"a": 1}
    # 嵌套对象与数组也要能过
    assert _loads_json_object('```json\n{"items":[{"id":"a"}],"n":2}\n```') == {"items": [{"id": "a"}], "n": 2}


def test_still_rejects_what_is_not_a_json_object():
    with pytest.raises(ValueError):
        _loads_json_object("")
    with pytest.raises(ValueError):
        _loads_json_object(None)
    with pytest.raises(ValueError):
        _loads_json_object("not json at all")
    with pytest.raises(ValueError):
        _loads_json_object("[1, 2, 3]")
    with pytest.raises(ValueError):
        _loads_json_object('```json\n{"a": 1}\n')  # 围栏没闭合


class _FakeResponse:
    status_code = 200

    def __init__(self, content):
        self._content = content

    def json(self):
        return {"choices": [{"message": {"content": self._content}, "finish_reason": "stop"}], "usage": {}}


class _FakeClient:
    content = ""

    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        return _FakeResponse(type(self).content)


def test_the_deepseek_adapter_accepts_a_fenced_response(monkeypatch):
    """围着围栏的返回也要能走通——这是换用百炼后最常见的一种偏差。

    刻意不用 pytest-asyncio（本仓库没装）：直接 asyncio.run 驱动协程。
    """
    from app import qmd
    monkeypatch.setattr(qmd.httpx, "AsyncClient", _FakeClient)
    provider = DeepSeekProvider(api_key="k", model="deepseek-v4-pro", base_url="https://example.invalid/v1")

    _FakeClient.content = '```json\n{"ok": true}\n```'
    assert asyncio.run(provider.generate_json(system="s", user="u", schema={}, task="interaction_draft_1")) == {"ok": True}

    _FakeClient.content = "definitely not json"
    with pytest.raises(ProviderError) as failure:
        asyncio.run(provider.generate_json(system="s", user="u", schema={}, task="interaction_draft_1"))
    assert "invalid JSON" in str(failure.value)


def test_bl_provider_isolates_config_key_and_passes_messages_via_stdin(monkeypatch, tmp_path):
    from app import model_providers

    cfg_dir = tmp_path / "bailian"
    cfg_dir.mkdir()
    (cfg_dir / "config.json").write_text(
        json.dumps({"api_key": "sk-config-own", "base_url": "https://ws.example.invalid"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BAILIAN_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-tts-other")
    monkeypatch.setenv("DASHSCOPE_BASE_URL", "https://tts.example.invalid")

    captured = {}

    class _FakeProcess:
        returncode = 0

        async def communicate(self, input_bytes=None):
            captured["stdin"] = input_bytes
            body = json.dumps({"choices": [{"message": {"content": '{"scenes": []}'}}], "usage": {"total_tokens": 12}})
            return body.encode("utf-8"), b""

    async def fake_exec(*args, **kwargs):
        captured["args"] = args
        captured["env"] = kwargs.get("env") or {}
        return _FakeProcess()

    monkeypatch.setattr(model_providers.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(model_providers.shutil, "which", lambda exe: exe)

    result = asyncio.run(
        model_providers.BlProvider().generate_json(
            system="系统规则",
            user="咖啡店涨价",
            schema={"type": "object"},
            task="teaching_video_script",
        )
    )
    assert result == {"scenes": []}
    assert "--messages-file" in captured["args"] and "-" in captured["args"]
    assert "DASHSCOPE_API_KEY" not in captured["env"]
    assert "DASHSCOPE_BASE_URL" not in captured["env"]
    sent = json.loads(captured["stdin"].decode("utf-8"))
    assert sent[0]["role"] == "system" and "系统规则" in sent[0]["content"]
    assert sent[1] == {"role": "user", "content": "咖啡店涨价"}
