"""Provider wire contracts against in-memory HTTP transports, never live APIs."""
import asyncio
import json

import httpx
import pytest

from app.qmd import DeepSeekProvider, OpenAIProvider, ProviderError


def install_transport(monkeypatch, handler):
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr("app.qmd.httpx.AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs))


def invoke(provider):
    return asyncio.run(provider.generate_json(system="rules", user="source data",
        schema={"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        task="word_to_qmd_v1"))


def test_openai_completed_stream_uses_responses_schema_and_records_usage(monkeypatch):
    monkeypatch.setenv("GPT_REASONING_EFFORT", "low")
    requests = []
    expected = {"ok": True}
    usage = {"input_tokens": 11, "output_tokens": 4, "total_tokens": 15}
    def handler(request):
        requests.append(request)
        events = [
            {"type": "response.created", "response": {"id": "fixture"}},
            {"type": "response.output_text.delta", "delta": '{"ok":'},
            {"type": "response.output_text.delta", "delta": 'true}'},
            {"type": "response.completed", "response": {"id": "fixture", "status": "completed", "usage": usage,
                "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(expected)}]}]}},
        ]
        content = "\n\n".join("data: " + json.dumps(event) for event in events) + "\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=content)
    install_transport(monkeypatch, handler)
    provider = OpenAIProvider(api_key="test-only-not-real", base_url="https://provider.invalid/v1")
    assert invoke(provider) == expected
    assert provider.last_usage == usage
    payload = json.loads(requests[0].content)
    assert requests[0].url.path == "/v1/responses"
    assert payload["stream"] is True
    assert payload["reasoning"]["effort"] == "low"
    assert payload["text"]["format"]["type"] == "json_schema"
    assert payload["text"]["format"]["strict"] is True
    assert payload["input"][0] == {"role": "system", "content": "rules"}


@pytest.mark.parametrize("event_type", ["response.failed", "response.incomplete", "error"])
def test_openai_failed_stream_never_accepts_partial_json(monkeypatch, event_type):
    def handler(request):
        events = [{"type": "response.output_text.delta", "delta": '{"ok": true}'}, {"type": event_type}]
        return httpx.Response(200, headers={"content-type": "text/event-stream"},
                              content="\n\n".join("data: " + json.dumps(event) for event in events))
    install_transport(monkeypatch, handler)
    with pytest.raises(ProviderError) as error:
        invoke(OpenAIProvider(api_key="test-only-not-real"))
    assert error.value.code == "MODEL_RESPONSE_FAILED"


def test_openai_stream_eof_requires_a_completed_event_even_when_json_is_valid(monkeypatch):
    install_transport(monkeypatch, lambda request: httpx.Response(200,
        headers={"content-type": "text/event-stream"},
        content='data: {"type":"response.output_text.delta","delta":"{\\"ok\\":true}"}\n\n'))
    with pytest.raises(ProviderError) as error:
        invoke(OpenAIProvider(api_key="test-only-not-real"))
    assert error.value.code == "MODEL_RESPONSE_FAILED"
    assert error.value.retryable is True


@pytest.mark.parametrize("status,code,retryable", [(401, "MODEL_AUTH_FAILED", False),
                                                 (403, "MODEL_AUTH_FAILED", False),
                                                 (429, "MODEL_PROVIDER_ERROR", True),
                                                 (503, "MODEL_PROVIDER_ERROR", True)])
def test_openai_http_error_classification_does_not_expose_response_content(monkeypatch, status, code, retryable):
    install_transport(monkeypatch, lambda request: httpx.Response(status, json={"error": "sensitive body fixture"}))
    with pytest.raises(ProviderError) as error:
        invoke(OpenAIProvider(api_key="test-only-not-real"))
    assert error.value.code == code
    assert error.value.retryable is retryable
    assert "sensitive" not in str(error.value)


def test_openai_accepts_nonstream_json_response_for_compatible_gateway(monkeypatch):
    install_transport(monkeypatch, lambda request: httpx.Response(200, json={
        "output_text": '{"value": 2}', "usage": {"total_tokens": 3},
    }))
    provider = OpenAIProvider(api_key="test-only-not-real")
    assert invoke(provider) == {"value": 2}
    assert provider.last_usage["total_tokens"] == 3


def test_deepseek_interaction_has_large_response_budget_without_changing_legacy(monkeypatch):
    requests = []
    monkeypatch.setenv("DEEPSEEK_INTERACTION_MAX_TOKENS", "32768")
    monkeypatch.setenv("MODEL_READ_TIMEOUT_SECONDS", "300")
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"resources": []}'}}], "usage": {"total_tokens": 9}})
    install_transport(monkeypatch, handler)
    provider = DeepSeekProvider(api_key="test-only")
    for task in ("interaction_revising", "qmd_to_course_resources_v1"):
        asyncio.run(provider.generate_json(system="JSON rules", user="fixture", schema={"type": "object"}, task=task))
    assert json.loads(requests[0].content)["max_tokens"] == 32768
    assert requests[0].extensions["timeout"]["read"] == 300
    assert "max_tokens" not in json.loads(requests[1].content)
    assert requests[1].extensions["timeout"]["read"] == 120
    assert provider.last_usage == {"total_tokens": 9}


def test_deepseek_truncated_interaction_is_rejected_even_with_parseable_json(monkeypatch):
    install_transport(monkeypatch, lambda request: httpx.Response(200, json={
        "choices": [{"finish_reason": "length", "message": {"content": '{"resources": []}'}}],
        "usage": {"total_tokens": 32768},
    }))
    provider = DeepSeekProvider(api_key="test-only")
    with pytest.raises(ProviderError) as caught:
        asyncio.run(provider.generate_json(system="JSON", user="fixture", schema={"type": "object"}, task="interaction_revising"))
    assert caught.value.code == "MODEL_RESPONSE_FAILED"
    assert provider.last_usage == {"total_tokens": 32768}
