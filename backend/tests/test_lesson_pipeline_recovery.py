"""A final-review interruption must never rerun successful model stages."""
import asyncio
from copy import deepcopy

import pytest

from app import lesson_pipeline as pipeline
from app.qmd import DeepSeekProvider, OpenAIProvider, ProviderError
from test_lesson_pipeline import blueprint, chapter, draft, invocation, review


def install_providers(monkeypatch, chapter, invocation, *, final_failures):
    calls, retry_states = [], []
    final_attempts = 0

    async def gpt(self, **kwargs):
        nonlocal final_attempts
        task = kwargs["task"]
        calls.append(task)
        self.last_usage = {"total_tokens": 7}
        if task in {"interaction_planning", "interaction_planning_supplement"}:
            return blueprint(chapter)
        if task == "interaction_reviewing":
            return review("revise")
        assert task == "interaction_final_review"
        final_attempts += 1
        if final_attempts <= final_failures:
            raise ProviderError("fixture interruption", "MODEL_RESPONSE_FAILED", True, reason="server_error")
        return review("pass", resolved=True)

    async def deepseek(self, **kwargs):
        calls.append(kwargs["task"])
        self.last_usage = {"total_tokens": 11}
        result = draft()
        if kwargs["task"] == "interaction_revising":
            result["resources"][0]["description"] = "教学模拟；回测误差是观测值与过去窗口平均的差。"
        else:
            assert kwargs["task"] == "interaction_draft_1"
        return deepcopy(result)

    async def sleep(delay):
        retry_states.append(deepcopy(invocation["job"].get("provider_retry")))

    monkeypatch.setattr(OpenAIProvider, "generate_json", gpt)
    monkeypatch.setattr(DeepSeekProvider, "generate_json", deepseek)
    monkeypatch.setattr("app.qmd.asyncio.sleep", sleep)
    return calls, retry_states


def test_transient_final_review_retries_only_review_and_records_each_request(invocation, monkeypatch, chapter):
    calls, retry_states = install_providers(monkeypatch, chapter, invocation, final_failures=1)
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert calls == ["interaction_planning", "interaction_draft_1", "interaction_reviewing",
                     "interaction_revising", "interaction_final_review", "interaction_final_review"]
    assert result["generation_evidence"]["final_review_report"]["verdict"] == "pass"
    assert result["generation_evidence"]["revision_report"]["performed"] is True
    usage = [row for row in invocation["job"]["pipeline_usage"] if row["stage"] == "final_review"]
    assert [row["completed"] for row in usage] == [False, True]
    assert [row["transport_attempt"] for row in usage] == [1, 2]
    assert [row["attempt"] for row in usage] == [0, 0]
    assert [row["total_tokens"] for row in usage] == [7, 7]
    assert retry_states[0]["stage"] == "final_review" and retry_states[0]["attempt"] == 2
    assert invocation["job"]["provider_retry"] is None


def test_failed_final_review_keeps_successful_caches_and_retry_resumes_it(invocation, monkeypatch, chapter):
    calls, retry_states = install_providers(monkeypatch, chapter, invocation, final_failures=3)
    with pytest.raises(ProviderError) as caught:
        asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert caught.value.code == "MODEL_RESPONSE_FAILED"
    assert calls.count("interaction_final_review") == 3
    assert len(retry_states) == 2 and invocation["job"]["provider_retry"] is None
    assert not (invocation["store"].storage_dir / "pipeline_job_fixture_final_review.json").exists()
    assert (invocation["store"].storage_dir / "pipeline_job_fixture_revising.json").exists()
    assert all(not row["completed"] for row in invocation["job"]["pipeline_usage"] if row["stage"] == "final_review")

    calls.clear()
    result = asyncio.run(pipeline.run_lesson_pipeline(**invocation))
    assert calls == ["interaction_final_review"]
    assert result["generation_evidence"]["final_review_report"]["verdict"] == "pass"
    reused = [row for row in invocation["job"]["pipeline_usage"] if row.get("reused_checkpoint")]
    assert {row["stage"] for row in reused} == {"planning", "draft_1", "reviewing", "revising"}
