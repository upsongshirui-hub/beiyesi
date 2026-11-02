"""Terminal provider events and bounded, observable recovery; no live APIs."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app.qmd import OpenAIProvider, ProviderError, _provider_call
from test_qmd_providers import install_transport, invoke


def event_response(event):
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          content="data: " + json.dumps(event) + "\n\n")


def test_completed_stream_does_not_wait_for_gateway_to_close(monkeypatch):
    class OpenConnection(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"type":"response.completed","response":{"status":"completed","output_text":"{\\"ok\\":true}"}}\n\n'
            raise AssertionError("Read past completed event; gateway may never close")

    install_transport(monkeypatch, lambda request: httpx.Response(200,
        headers={"content-type": "text/event-stream"}, stream=OpenConnection()))
    assert invoke(OpenAIProvider(api_key="test-only")) == {"ok": True}


@pytest.mark.parametrize("event_type,detail,retryable,reason", [
    ("response.failed", {"error": {"code": "server_error"}}, True, "server_error"),
    ("response.failed", {}, True, "stream_failure"),
    ("response.incomplete", {}, True, "incomplete_response"),
    ("response.incomplete", {"incomplete_details": {"reason": "max_output_tokens"}}, False, "max_output_tokens"),
    ("response.incomplete", {"incomplete_details": {"reason": "content_filter"}}, False, "content_filter"),
    ("response.failed", {"error": {"code": "insufficient_quota"}}, False, "insufficient_quota"),
    ("response.failed", {"error": {"code": "unexpected-secret-provider-code"}}, False, "unclassified_provider_error"),
])
def test_failed_event_keeps_usage_and_safe_reason_only(monkeypatch, event_type, detail, retryable, reason):
    body = {**detail, "output_text": '{"verdict":"pass"}', "usage": {"total_tokens": 19}}
    body.setdefault("error", {})["message"] = "private upstream details and credentials"
    install_transport(monkeypatch, lambda request: event_response({"type": event_type, "response": body}))
    provider = OpenAIProvider(api_key="test-only")
    with pytest.raises(ProviderError) as caught:
        invoke(provider)
    assert caught.value.code == "MODEL_RESPONSE_FAILED"
    assert caught.value.retryable is retryable and caught.value.reason == reason
    assert provider.last_usage == {"total_tokens": 19}
    assert "private" not in str(caught.value) and "secret" not in caught.value.reason


def test_stream_auth_failure_does_not_retry(monkeypatch):
    install_transport(monkeypatch, lambda request: event_response({"type": "error", "code": "invalid_api_key"}))
    with pytest.raises(ProviderError) as caught:
        invoke(OpenAIProvider(api_key="test-only"))
    assert caught.value.code == "MODEL_AUTH_FAILED" and caught.value.retryable is False


@pytest.mark.parametrize("status", ["incomplete", "failed", "in_progress", "cancelled"])
def test_nonstream_unsuccessful_state_cannot_approve_parseable_partial_json(monkeypatch, status):
    install_transport(monkeypatch, lambda request: httpx.Response(200,
        json={"status": status, "output_text": '{"verdict":"pass"}', "usage": {"total_tokens": 3}}))
    with pytest.raises(ProviderError) as caught:
        invoke(OpenAIProvider(api_key="test-only"))
    assert caught.value.code == "MODEL_RESPONSE_FAILED"


@pytest.mark.parametrize("data", ['{"type":', '[]'])
def test_malformed_stream_is_safe_retryable_failure(monkeypatch, data):
    install_transport(monkeypatch, lambda request: httpx.Response(200,
        headers={"content-type": "text/event-stream"}, content="data: " + data + "\n\n"))
    with pytest.raises(ProviderError) as caught:
        invoke(OpenAIProvider(api_key="test-only"))
    assert caught.value.code == "MODEL_RESPONSE_FAILED"
    assert caught.value.reason == "malformed_stream_event" and caught.value.retryable


def test_provider_call_records_all_attempts_and_backs_off_only_current_request(monkeypatch):
    provider = SimpleNamespace(model="test-only", last_usage={})
    seen, retries, delays = [], [], []

    async def generate(**kwargs):
        seen.append(kwargs)
        provider.last_usage = {"total_tokens": len(seen)}
        if len(seen) == 1:
            raise ProviderError("fixture", "MODEL_RESPONSE_FAILED", True, reason="server_error")
        return {"verdict": "pass"}

    async def sleep(delay):
        delays.append(delay)

    provider.generate_json = generate
    monkeypatch.setattr("app.qmd.asyncio.sleep", sleep)
    records = []
    assert asyncio.run(_provider_call(provider, task="interaction_final_review",
                                     on_attempt=records.append, on_retry=retries.append)) == {"verdict": "pass"}
    assert seen == [{"task": "interaction_final_review"}] * 2
    assert [row["transport_attempt"] for row in records] == [1, 2]
    assert [row["completed"] for row in records] == [False, True]
    assert [row["total_tokens"] for row in records] == [1, 2]
    assert records[0]["reason"] == "server_error"
    assert retries == [{"attempt": 2, "max_attempts": 3, "delay_seconds": 1,
                        "error_code": "MODEL_RESPONSE_FAILED", "reason": "server_error"}]
    assert delays == [1]


def test_heartbeat_without_result_obeys_total_request_deadline(monkeypatch):
    provider = SimpleNamespace(model="test-only", last_usage={})
    attempts, records, timeouts = [], [], []
    real_wait_for = asyncio.wait_for

    async def generate(**kwargs):
        attempts.append(kwargs)
        await asyncio.Event().wait()

    async def short_wait_for(awaitable, timeout):
        timeouts.append(timeout)
        return await real_wait_for(awaitable, timeout=0.005)

    async def sleep(delay):
        pass

    provider.generate_json = generate
    monkeypatch.setenv("MODEL_REQUEST_TIMEOUT_SECONDS", "37")
    monkeypatch.setattr("app.qmd.asyncio.wait_for", short_wait_for)
    monkeypatch.setattr("app.qmd.asyncio.sleep", sleep)
    with pytest.raises(ProviderError) as caught:
        asyncio.run(_provider_call(provider, task="interaction_final_review", on_attempt=records.append))
    assert caught.value.code == "MODEL_TIMEOUT"
    assert len(attempts) == len(records) == 3 and timeouts == [37] * 3
    assert all(row["reason"] == "request_timeout" and not row["completed"] for row in records)


def test_cancellation_is_not_retried(monkeypatch):
    provider = SimpleNamespace(model="test-only", last_usage={})
    calls, records = [], []

    async def generate(**kwargs):
        calls.append(kwargs)
        raise asyncio.CancelledError()

    provider.generate_json = generate
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(_provider_call(provider, on_attempt=records.append))
    assert len(calls) == len(records) == 1 and records[0]["completed"] is False
