"""Live acceptance cannot reuse local QMD or an unrelated historical GPT job."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("accept_qmd", Path(__file__).parents[2] / "tools/accept_qmd.py")
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


def test_acceptance_cookie_is_stable_and_isolated_from_formal_and_other_stores(tmp_path):
    first = acceptance.acceptance_settings(tmp_path / 'first', 'live', 8018)
    same = acceptance.acceptance_settings(tmp_path / 'first', 'live', 8019)
    other = acceptance.acceptance_settings(tmp_path / 'other', 'local', 8015)
    assert first.session_cookie == same.session_cookie
    assert first.session_cookie != other.session_cookie
    assert first.session_cookie != 'jinke_session'
    assert first.portal_environment_label == '真实模型验收环境'
    assert other.portal_environment_label == '本地结构验收环境'


@pytest.fixture
def provenance(tmp_path):
    source_id, source_hash = "src_fixture", "a" * 64
    qmd = {"source_document_version": source_hash, "blocks": [{"block_id": "one", "content": "original"}]}
    revision = {"revision_id": "rev_generated", "source_document_id": source_id, "kind": "qmd_generated",
                "parent_revision_id": "rev_confirmed", "qmd": qmd}
    job = {"job_id": "job_fixture", "source_document_id": source_id, "source_sha256": source_hash,
           "operation": "word_to_qmd", "status": "succeeded", "provider": "gpt-6-astra", "dry_run": False,
           "input_revision_id": "rev_confirmed", "result": {"head_revision_id": "rev_generated",
           "revision_id": "rev_generated", "qmd": qmd}}
    uploaded = {"source_document_id": source_id, "source_document": {"source_sha256": source_hash},
                "head_revision_id": "rev_generated", "qmd": qmd}

    def write(value):
        identity = value.get("job_id") or value["revision_id"]
        (tmp_path / f"{identity}.json").write_text(json.dumps(value), encoding="utf-8")

    write(revision)
    write(job)
    return tmp_path, uploaded, revision, job, write


def invoke(provenance):
    directory, uploaded, *_ = provenance
    return acceptance.verified_live_qmd_resume(directory, uploaded, "gpt-6-astra")


def test_live_generation_on_current_chain_can_resume(provenance):
    result = invoke(provenance)
    assert result["job_id"] == "job_fixture"
    assert result["generated_revision_id"] == "rev_generated"
    assert result["descendant_revision_count"] == 0


def test_teacher_edit_descendant_keeps_live_provenance_and_is_not_overwritten(provenance):
    directory, uploaded, revision, _, write = provenance
    edited = {**revision, "revision_id": "rev_edited", "parent_revision_id": revision["revision_id"],
              "kind": "teacher_edit", "qmd": deepcopy(revision["qmd"])}
    edited["qmd"]["blocks"][0]["content"] = "teacher modification"
    write(edited)
    uploaded.update(head_revision_id="rev_edited", qmd=edited["qmd"])
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()}
    result = invoke(provenance)
    assert result["current_revision_id"] == "rev_edited"
    assert result["generated_revision_id"] == "rev_generated"
    assert result["descendant_revision_count"] == 1
    assert before == {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in directory.iterdir()}


@pytest.mark.parametrize("mutation", ["local", "failed", "missing_dry_run", "wrong_source", "wrong_hash",
                                    "wrong_parent", "wrong_output", "wrong_provider"])
def test_unverified_generation_refuses_live_resume_without_changes(provenance, mutation):
    directory, _, _, job, write = provenance
    if mutation == "local":
        job.update(provider="local-deterministic", dry_run=True)
    elif mutation == "failed":
        job["status"] = "failed"
    elif mutation == "missing_dry_run":
        del job["dry_run"]
    elif mutation == "wrong_source":
        job["source_document_id"] = "src_other"
    elif mutation == "wrong_hash":
        job["source_sha256"] = "b" * 64
    elif mutation == "wrong_parent":
        job["input_revision_id"] = "rev_other"
    elif mutation == "wrong_output":
        job["result"] = deepcopy(job["result"])
        job["result"]["qmd"]["blocks"] = []
    else:
        job["provider"] = "other-model"
    write(job)
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    with pytest.raises(RuntimeError, match="existing teacher edits were not overwritten"):
        invoke(provenance)
    assert before == {p.name: p.read_bytes() for p in directory.iterdir()}


def test_old_live_job_cannot_validate_newer_local_generation(provenance):
    _, uploaded, revision, _, write = provenance
    local = {**revision, "revision_id": "rev_local", "parent_revision_id": revision["revision_id"]}
    write(local)
    uploaded["head_revision_id"] = local["revision_id"]
    # Even identical QMD text cannot make the older live output current.
    with pytest.raises(RuntimeError, match="no verified live GPT provenance"):
        invoke(provenance)


def test_broken_revision_chain_refuses_resume(provenance):
    _, uploaded, revision, _, write = provenance
    edited = {**revision, "revision_id": "rev_edited", "parent_revision_id": "rev_edited", "kind": "teacher_edit"}
    write(edited)
    uploaded["head_revision_id"] = edited["revision_id"]
    with pytest.raises(RuntimeError):
        invoke(provenance)


def test_loaded_review_draft_and_teacher_save_keep_verified_live_qmd_provenance(provenance):
    directory, uploaded, revision, _, write = provenance
    draft = {**revision, "revision_id": "rev_reviewdraft", "parent_revision_id": revision["revision_id"],
             "kind": "resources_review_draft", "resources": {"generation_evidence": {
                 "final_review_report": {"verdict": "revise"}, "review_draft": {"requires_review": True}}}}
    edited = {**draft, "revision_id": "rev_teacherafterdraft", "parent_revision_id": draft["revision_id"],
              "kind": "teacher_resource_edit"}
    write(draft)
    write(edited)
    uploaded.update(head_revision_id=edited["revision_id"], qmd=edited["qmd"])
    before = {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in directory.iterdir()}
    result = invoke(provenance)
    assert result["generated_revision_id"] == revision["revision_id"]
    assert result["current_revision_id"] == edited["revision_id"]
    assert result["descendant_revision_count"] == 2
    assert result["provider"] == "gpt-6-astra" and result["dry_run"] is False
    assert before == {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in directory.iterdir()}


@pytest.mark.parametrize("mutation", ["local_generation_job", "superseding_unverified_qmd"])
def test_review_draft_never_substitutes_for_verified_live_gpt_job(provenance, mutation):
    directory, uploaded, revision, job, write = provenance
    parent = revision["revision_id"]
    if mutation == "local_generation_job":
        job.update(provider="local-deterministic", dry_run=True)
        write(job)
    else:
        local = {**revision, "revision_id": "rev_local", "parent_revision_id": revision["revision_id"]}
        write(local)
        parent = local["revision_id"]
    draft = {**revision, "revision_id": "rev_reviewdraft", "parent_revision_id": parent,
             "kind": "resources_review_draft"}
    write(draft)
    uploaded.update(head_revision_id=draft["revision_id"], qmd=draft["qmd"])
    before = {path.name: path.read_bytes() for path in directory.iterdir()}
    with pytest.raises(RuntimeError, match="no verified live GPT provenance"):
        invoke(provenance)
    assert before == {path.name: path.read_bytes() for path in directory.iterdir()}
