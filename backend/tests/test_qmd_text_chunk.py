"""Bounded text conversion retries and source-bound checkpoint migration."""
import asyncio
from copy import deepcopy
from datetime import datetime
import json
from types import SimpleNamespace

import pytest

from app.core import AppError
from app.qmd import (
    GenerationJobRequest, OpenAIProvider, ProviderError, QmdBlock, QmdDocument,
    QmdStore, _chunk_cache_path, _convert_text_chunk, _provider_qmd, _run_generation,
)
from app.qmd_conversion import CONVERSION_CONTRACT, conversion_payload


class FakeProvider:
    model = "fixture-model"
    base_url = "https://provider.invalid/v1"

    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.last_usage = {}

    async def generate_json(self, **kwargs):
        self.calls.append(kwargs)
        self.last_usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
        response = next(self.responses)
        if isinstance(response, BaseException):
            raise response
        return deepcopy(response)


@pytest.fixture
def batch(tmp_path):
    qmd = QmdDocument(source_document_version="a" * 64, blocks=[
        QmdBlock(block_id="text_one", block_type="paragraph", content="Original source text 10%.",
                 source_anchor=["fixture:p1"], source_hash="b" * 64),
        QmdBlock(block_id="media_two", block_type="figure", content={"image_refs": [{"asset_id": "original-asset"}]},
                 source_anchor=["fixture:p2"], source_hash="c" * 64),
    ])
    store = QmdStore(tmp_path)
    job = {"job_id": "job_fixture", "usage": [], "prompt_version": "word_to_qmd_v1",
           "owner_id": "owner_fixture", "input_revision_id": "revision_fixture"}
    store._jobs[job["job_id"]] = job
    return {"chunk": qmd, "index": 1, "total": 4, "store": store, "job": job}


def invoke(provider, batch):
    return asyncio.run(_convert_text_chunk(provider=provider, **batch))


def checkpoint(provider, batch, *, legacy=False):
    if legacy:
        payload = {"confirmed_qmd": _provider_qmd(batch["chunk"], preserve_structured=True),
                   "chunk_index": batch["index"] + 1, "total_chunks": batch["total"],
                   "conversion_contract": "preserve-structured-v2"}
    else:
        payload = {**conversion_payload(batch["chunk"]), "chunk_index": batch["index"] + 1,
                   "total_chunks": batch["total"], "conversion_contract": CONVERSION_CONTRACT}
    return _chunk_cache_path(batch["store"], batch["job"], provider, json.dumps(payload, ensure_ascii=False))


def test_malformed_response_gets_one_source_bound_correction_and_records_both_usages(batch):
    valid = conversion_payload(batch["chunk"])
    malformed = {**valid, "private-extra-name": "private-extra-value"}
    provider = FakeProvider([malformed, valid])

    result = invoke(provider, batch)

    assert [row.block_id for row in result] == [row.block_id for row in batch["chunk"].blocks]
    assert len(provider.calls) == 2
    initial, correction = [json.loads(call["user"]) for call in provider.calls]
    assert correction["blocks"] == initial["blocks"] == valid["blocks"]
    assert correction["validation_errors"]
    assert "private-extra" not in provider.calls[1]["user"]
    assert [row["attempt"] for row in batch["job"]["usage"]] == [0, 1]
    assert [row["validation_status"] for row in batch["job"]["usage"]] == ["failed", "passed"]
    assert [row["total_tokens"] for row in batch["job"]["usage"]] == [15, 15]
    assert json.loads(checkpoint(provider, batch).read_text(encoding="utf-8")) == valid
    assert "private-extra" not in (batch["store"].storage_dir / "job_fixture.json").read_text(encoding="utf-8")


def test_repeated_invalid_responses_stop_after_two_calls_and_preserve_usage(batch):
    provider = FakeProvider([{"blocks": None}, {"blocks": None}, conversion_payload(batch["chunk"])])

    with pytest.raises(AppError) as caught:
        invoke(provider, batch)

    assert len(provider.calls) == 2
    assert caught.value.code == "QMD_RESPONSE_INVALID"
    assert caught.value.details["chunk"] == 2
    assert caught.value.details["repair_count"] == 1
    assert [row["validation_status"] for row in batch["job"]["usage"]] == ["failed", "failed"]
    assert sum(row["total_tokens"] for row in batch["job"]["usage"]) == 30
    assert not checkpoint(provider, batch).exists()
    assert batch["job"]["qmd_validation_events"][-1]["status"] == "rejected"


def test_nonretryable_provider_failure_is_not_retried_as_a_contract_error(batch):
    provider = FakeProvider([ProviderError("fixture failure", "MODEL_AUTH_FAILED")])
    with pytest.raises(ProviderError) as caught:
        invoke(provider, batch)
    assert caught.value.code == "MODEL_AUTH_FAILED"
    assert len(provider.calls) == 1
    assert batch["job"]["usage"][0]["validation_status"] == "incomplete"
    assert batch["job"]["usage"][0]["total_tokens"] == 15


def test_cancelled_provider_records_known_usage_without_writing_a_checkpoint(batch):
    provider = FakeProvider([asyncio.CancelledError()])
    with pytest.raises(asyncio.CancelledError):
        invoke(provider, batch)
    assert len(provider.calls) == 1
    assert batch["job"]["usage"][0]["validation_status"] == "incomplete"
    assert batch["job"]["usage"][0]["total_tokens"] == 15
    assert not checkpoint(provider, batch).exists()


def test_valid_v3_checkpoint_is_read_without_provider_calls(batch):
    provider = FakeProvider([])
    valid = conversion_payload(batch["chunk"])
    path = checkpoint(provider, batch)
    batch["store"]._write_json(path, valid)
    before = path.stat().st_mtime_ns

    result = invoke(provider, batch)

    assert provider.calls == []
    assert [row.content for row in result] == [row.content for row in batch["chunk"].blocks]
    assert path.stat().st_mtime_ns == before
    assert batch["job"]["usage"] == [{"chunk": 2, "reused_checkpoint": True,
                                      "migrated_checkpoint": False, "validation_status": "passed"}]


def test_valid_v2_checkpoint_is_strictly_validated_then_migrated_without_model_calls(batch):
    provider = FakeProvider([])
    legacy = _provider_qmd(batch["chunk"], preserve_structured=True)
    legacy["blocks"][0]["content"] = "**Original source text 10%**."
    batch["store"]._write_json(checkpoint(provider, batch, legacy=True), legacy)

    result = invoke(provider, batch)

    assert provider.calls == []
    assert result[0].content == "**Original source text 10%**."
    assert result[1].content == batch["chunk"].blocks[1].content
    saved = json.loads(checkpoint(provider, batch).read_text(encoding="utf-8"))
    assert saved == {"blocks": [{"block_id": "text_one", "content": "**Original source text 10%**."}]}
    assert batch["job"]["usage"][0]["migrated_checkpoint"] is True


@pytest.mark.parametrize("mutation", ["hash", "anchor", "version", "summary"])
def test_invalid_legacy_provenance_or_changed_facts_cannot_be_migrated(batch, mutation):
    provider = FakeProvider([conversion_payload(batch["chunk"])])
    legacy = _provider_qmd(batch["chunk"], preserve_structured=True)
    if mutation == "hash":
        legacy["blocks"][0]["source_hash"] = "d" * 64
    elif mutation == "anchor":
        legacy["blocks"][0]["source_anchor"] = ["wrong:anchor"]
    elif mutation == "version":
        legacy["source_document_version"] = "d" * 64
    else:
        legacy["blocks"][0]["content"] = "Summary."
    batch["store"]._write_json(checkpoint(provider, batch, legacy=True), legacy)

    result = invoke(provider, batch)

    assert len(provider.calls) == 1
    assert result[0].content == batch["chunk"].blocks[0].content
    assert batch["job"]["usage"][0]["reused_checkpoint"] is False


@pytest.mark.parametrize("identity", ["owner", "revision", "model", "base_url", "index", "total"])
def test_legacy_checkpoint_identity_stays_isolated(batch, identity):
    provider = FakeProvider([conversion_payload(batch["chunk"])])
    legacy_path = checkpoint(provider, batch, legacy=True)
    batch["store"]._write_json(legacy_path, _provider_qmd(batch["chunk"], preserve_structured=True))
    if identity in {"owner", "revision"}:
        batch["job"]["owner_id" if identity == "owner" else "input_revision_id"] = "different_identity"
    elif identity in {"model", "base_url"}:
        setattr(provider, identity, "different-provider")
    else:
        batch[identity] += 1

    invoke(provider, batch)

    assert len(provider.calls) == 1
    assert batch["job"]["usage"][0]["reused_checkpoint"] is False
    assert legacy_path.exists()


@pytest.mark.parametrize("contents", ["broken JSON", '{"blocks": null}'])
def test_damaged_v3_cache_can_be_replaced_only_by_a_valid_model_result(batch, contents):
    valid = conversion_payload(batch["chunk"])
    provider = FakeProvider([valid])
    path = checkpoint(provider, batch)
    path.write_text(contents, encoding="utf-8")

    invoke(provider, batch)

    assert len(provider.calls) == 1
    assert json.loads(path.read_text(encoding="utf-8")) == valid


def test_structured_only_chunk_uses_local_preservation_and_no_model_calls(batch):
    batch["chunk"] = batch["chunk"].model_copy(update={"blocks": [batch["chunk"].blocks[1]]})
    provider = FakeProvider([])
    before = deepcopy(batch["chunk"].model_dump(mode="json"))

    result = invoke(provider, batch)

    assert provider.calls == []
    assert [row.model_dump() for row in result] == [row.model_dump() for row in batch["chunk"].blocks]
    assert batch["job"]["usage"] == [{"chunk": 2, "local_preservation": True, "validation_status": "passed"}]
    assert not list(batch["store"].storage_dir.glob("chunk_*.json"))
    result[0].content["image_refs"][0]["asset_id"] = "changed-result-only"
    assert batch["chunk"].model_dump(mode="json") == before


def test_whole_job_cancellation_stops_persisted_status_preserves_usage_and_propagates(batch, monkeypatch):
    store, job, qmd = batch["store"], batch["job"], batch["chunk"]
    source_id = "source_fixture"
    store._items[source_id] = {"source": SimpleNamespace(source_sha256=qmd.source_document_version)}
    job["status"] = "queued"
    store._write_json(store.storage_dir / f"{job['input_revision_id']}.json", {
        "confirmed_qmd": qmd.model_dump(mode="json"),
    })
    settings = SimpleNamespace(openai_api_key="fixture-only", gpt_model="fixture-model",
                               openai_base_url="https://provider.invalid/v1")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))
    calls = []

    async def cancelled_provider(self, **kwargs):
        calls.append(kwargs)
        self.last_usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
        # 教师在这次调用进行中点过“停止生成”：取消标志先落盘，随后任务被取消。
        # 只有这个组合才代表“取消”，否则是服务重启/关停（见下一个用例）。
        job["cancel_requested"] = True
        raise asyncio.CancelledError()

    monkeypatch.setattr(OpenAIProvider, "generate_json", cancelled_provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(_run_generation(job, GenerationJobRequest(source_document_id=source_id), request, store))

    assert len(calls) == 1
    persisted = json.loads((store.storage_dir / "job_fixture.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "cancelled"
    assert job["status"] == "cancelled"
    assert datetime.fromisoformat(persisted["completed_at"]).tzinfo is not None
    assert persisted["usage"] == job["usage"]
    assert persisted["usage"][0]["validation_status"] == "incomplete"
    assert persisted["usage"][0]["total_tokens"] == 15
    assert not list(store.storage_dir.glob("chunk_*.json"))


def test_worker_shutdown_without_teacher_cancel_marks_interrupted_and_resumable(batch, monkeypatch):
    """没有教师取消标志的 CancelledError 是“服务中断”，必须落 interrupted 并可续跑（P0-07）。"""
    store, job, qmd = batch["store"], batch["job"], batch["chunk"]
    source_id = "source_fixture"
    store._items[source_id] = {"source": SimpleNamespace(source_sha256=qmd.source_document_version)}
    job["status"] = "queued"
    store._write_json(store.storage_dir / f"{job['input_revision_id']}.json", {
        "confirmed_qmd": qmd.model_dump(mode="json"),
    })
    settings = SimpleNamespace(openai_api_key="fixture-only", gpt_model="fixture-model",
                               openai_base_url="https://provider.invalid/v1")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=settings)))

    async def interrupted_provider(self, **kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(OpenAIProvider, "generate_json", interrupted_provider)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(_run_generation(job, GenerationJobRequest(source_document_id=source_id), request, store))

    persisted = json.loads((store.storage_dir / "job_fixture.json").read_text(encoding="utf-8"))
    assert persisted["status"] == "interrupted"
    assert persisted["error_code"] == "WORKER_RESTARTED"
    assert persisted["resumable"] is True
    assert persisted["updated_at"]
