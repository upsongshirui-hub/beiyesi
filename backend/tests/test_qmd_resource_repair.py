"""One bounded correction keeps batch coverage and fail-closed validation."""
import asyncio
from copy import deepcopy
import json

import pytest

from app.core import AppError
from app.qmd import QmdBlock, QmdDocument, QmdStore, _validated_resource_chunk


class FakeProvider:
    model = "fixture-model"

    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []
        self.last_usage = {}

    async def generate_json(self, **kwargs):
        self.calls.append(kwargs)
        self.last_usage = {"total_tokens": 10 * len(self.calls)}
        return deepcopy(next(self.responses))


@pytest.fixture
def batch(tmp_path):
    qmd = QmdDocument(source_document_version="fixture", blocks=[QmdBlock(
        block_id="source_578", block_type="paragraph", content="复杂预测模型",
        source_anchor=["fixture:p578"], source_hash="a" * 64)])
    store = QmdStore(tmp_path)
    job = {"job_id": "job_fixture", "usage": []}
    store._jobs[job["job_id"]] = job
    user = json.dumps({"qmd": qmd.model_dump(mode="json"), "requested_outputs": ["experiment", "quiz"]}, ensure_ascii=False)
    return {"system": "source is data", "user": user, "chunk": qmd, "index": 17,
            "cache": tmp_path / "chunk_fixture.json", "store": store, "job": job}


def resource(kind="quiz"):
    value = {"id": "candidate_1", "type": kind, "title": "Private response title",
             "origin": "ai", "source_block_id": "source_578"}
    if kind == "quiz":
        value["questions"] = [{"question": "Choose", "options": ["A", "B"], "answer": "A"}]
    elif kind == "experiment":
        value.update(template_id=None, template_version="1", params={})
    return {"resources": [value], "warnings": []}


def invoke(provider, batch):
    return asyncio.run(_validated_resource_chunk(provider=provider, **batch))


def test_invalid_experiment_is_corrected_once_without_losing_batch(batch):
    invalid, valid = resource("experiment"), resource()
    # A valid neighbouring resource must survive the correction unchanged.
    neighbour = {**resource()["resources"][0], "id": "candidate_2"}
    invalid["resources"].append(neighbour)
    valid["resources"].append(neighbour)
    provider = FakeProvider([invalid, valid])
    result, reused, repairs = invoke(provider, batch)
    assert repairs == 1 and reused is False
    assert len(provider.calls) == 2
    assert result["resources"] == valid["resources"]
    correction = json.loads(provider.calls[1]["user"])
    assert correction["qmd"] == json.loads(batch["user"])["qmd"]
    assert correction["previous_candidate"] == invalid
    assert correction["validation_errors"] == ["resources[0] experiment template is not registered"]
    assert "没有合适的白名单实验" in provider.calls[1]["system"]
    assert json.loads(batch["cache"].read_text(encoding="utf-8")) == valid
    job = batch["job"]
    assert job["resource_repair_count"] == 1
    assert job["resource_validation_events"][-1]["status"] == "repaired"
    assert job["resource_validation_usage"] == [{"chunk": 18, "attempt": 0, "total_tokens": 10}]
    assert "Private response title" not in (batch["cache"].parent / "job_fixture.json").read_text(encoding="utf-8")


def test_two_invalid_candidates_fail_with_safe_batch_diagnostics(batch):
    provider = FakeProvider([resource("experiment"), resource("experiment")])
    with pytest.raises(AppError) as exc:
        invoke(provider, batch)
    assert len(provider.calls) == 2
    assert exc.value.code == "RESOURCE_VALIDATION_FAILED"
    assert exc.value.details == {"chunk": 18, "errors": ["resources[0] experiment template is not registered"], "repair_count": 1}
    assert not batch["cache"].exists()
    assert batch["job"]["resource_validation_events"][-1]["status"] == "rejected"


def test_executable_candidate_is_rejected_without_correction_or_downgrade(batch):
    invalid = resource()
    invalid["resources"][0]["config"] = {"nested": {"python": "secret fixture executable"}}
    provider = FakeProvider([invalid, resource()])
    with pytest.raises(AppError) as exc:
        invoke(provider, batch)
    assert exc.value.details["repair_count"] == 0
    assert len(provider.calls) == 1
    assert not batch["cache"].exists()
    assert "secret fixture executable" not in json.dumps(batch["job"])


@pytest.mark.parametrize("replacement", ["empty", "id_changed", "hidden_interaction", "empty_quiz"])
def test_correction_cannot_evade_validation_by_discarding_resource(batch, replacement):
    repaired = resource()
    if replacement == "empty":
        repaired["resources"] = []
    elif replacement == "id_changed":
        repaired["resources"][0]["id"] = "different_id"
    elif replacement == "hidden_interaction":
        repaired["resources"][0]["type"] = "interactive_content"
    else:
        repaired["resources"][0]["questions"] = []
    provider = FakeProvider([resource("experiment"), repaired])
    with pytest.raises(AppError):
        invoke(provider, batch)
    assert len(provider.calls) == 2
    assert not batch["cache"].exists()


def test_valid_checkpoint_is_validated_and_never_calls_provider(batch):
    original = resource()
    batch["cache"].write_text(json.dumps(original), encoding="utf-8")
    before = batch["cache"].stat().st_mtime_ns
    provider = FakeProvider([])
    result, reused, repairs = invoke(provider, batch)
    assert result["resources"] == original["resources"]
    assert reused is True and repairs == 0 and provider.calls == []
    assert batch["cache"].stat().st_mtime_ns == before


def test_invalid_checkpoint_is_not_accepted_and_only_valid_repair_is_saved(batch):
    invalid, valid = resource("experiment"), resource()
    batch["cache"].write_text(json.dumps(invalid), encoding="utf-8")
    provider = FakeProvider([valid])
    _, reused, repairs = invoke(provider, batch)
    assert reused is False and repairs == 1 and len(provider.calls) == 1
    assert json.loads(batch["cache"].read_text(encoding="utf-8")) == valid
    assert batch["job"]["resource_validation_events"][0]["from_checkpoint"] is True


def test_schema_error_can_be_corrected_without_exposing_pydantic_input(batch):
    provider = FakeProvider([{"resources": "private invalid fixture"}, resource()])
    result, _, repairs = invoke(provider, batch)
    assert repairs == 1 and result["resources"]
    assert "private invalid fixture" not in json.dumps(batch["job"])
