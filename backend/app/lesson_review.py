"""Owner-scoped access to validated candidates whose model review did not pass."""
from copy import deepcopy
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .core import AppError, require_roles
from .qmd import _settings_write_store, QmdDocument, _frontend_blocks, _item_view, _settings_store, serialize_qmd


router = APIRouter(tags=["教材与 QMD"])


class LoadReviewDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_head_revision_id: str = Field(min_length=1, max_length=100)
    # 逐条采纳（T4.4）：只载入这些资源 id；省略表示载入整份草稿。
    accepted_resource_ids: list[str] | None = Field(default=None, max_length=200)


def _adopt_resources(bundle: dict[str, Any], accepted: list[str] | None) -> dict[str, Any]:
    """逐条采纳：只保留教师选中的资源，并把取舍如实记进草稿证据。

    省略选择时载入整份草稿（与既有行为一致）。被拒绝的资源不会进入课程，
    但草稿文件本身保持原样，教师之后仍可再次查看或重新载入。
    """
    bundle = deepcopy(bundle)
    if accepted is None:
        return bundle
    wanted = list(dict.fromkeys(str(resource_id) for resource_id in accepted))
    if not wanted:
        raise AppError(422, "EMPTY_DRAFT_SELECTION", "请至少保留一项资源；不需要任何资源时请直接关闭草稿")
    known = {str(resource.get("id")) for resource in bundle["resources"]}
    unknown = sorted(set(wanted) - known)
    if unknown:
        raise AppError(422, "UNKNOWN_DRAFT_RESOURCE", "选中的资源不在草稿中",
                       {"resource_ids": unknown})
    keep = set(wanted)
    bundle["resources"] = [resource for resource in bundle["resources"]
                           if str(resource.get("id")) in keep]
    blueprint = bundle["generation_evidence"]["design_blueprint"]
    adopted = {resource.get("blueprint_item_id") for resource in bundle["resources"]}
    rejected = sorted(design_item["item_id"] for design_item in blueprint["items"]
                      if design_item["item_id"] not in adopted)
    bundle["generation_evidence"]["review_draft"] = {
        **bundle["generation_evidence"].get("review_draft", {}),
        "partial": True,
        "accepted_resource_ids": sorted(keep),
        "rejected_item_ids": rejected,
    }
    bundle["warnings"] = [*bundle.get("warnings", []),
                          "本次只载入了审核草稿中的 %d 项资源，其余未采纳。" % len(bundle["resources"])]
    return bundle


def _artifact_path(store, job):
    # Construct from a server-owned job ID, never from a requested artifact path.
    if not re.fullmatch(r"job_[A-Za-z0-9_-]+", job["job_id"]):
        raise AppError(404, "REVIEW_DRAFT_NOT_FOUND", "未找到可处理的审核草稿")
    return store.storage_dir / f"pipeline_{job['job_id']}_review_draft.json"


def _summary(bundle: dict[str, Any]) -> dict[str, Any]:
    evidence = bundle["generation_evidence"]
    issues = evidence["final_review_report"]["issues"]
    return {"resource_count": len(evidence["design_blueprint"]["items"]),
            "core_count": sum(item["kind"] == "rich" for item in evidence["design_blueprint"]["items"]),
            "blocking_issue_count": sum(issue["severity"] == "blocking" for issue in issues),
            "warning_issue_count": sum(issue["severity"] == "warning" for issue in issues),
            "execution_passed": evidence["execution_report"]["passed"],
            "final_verdict": evidence["final_review_report"]["verdict"]}


def _resource_generation_state(bundle: dict[str, Any]) -> tuple[bool, str]:
    evidence = bundle["generation_evidence"]
    provider = next((row.get("provider") for row in reversed(evidence["stage_evidence"])
                     if (row.get("stage") in {"drafting", "revising"} or row.get("stage", "").startswith("draft_"))
                     and isinstance(row.get("provider"), str)
                     and row["provider"] not in {"not-required", "not-run-local-mode", ""}), None)
    if not isinstance(evidence.get("dry_run"), bool) or provider is None:
        raise ValueError("candidate generation provenance is incomplete")
    return evidence["dry_run"], provider


def save_review_draft(store, job, qmd: QmdDocument, bundle: dict[str, Any]) -> None:
    """Persist only a final, contract-validated bundle; never install it implicitly."""
    from .lesson_pipeline import _hash
    bundle = deepcopy(bundle)
    for resource in bundle["resources"]:
        resource.update(status="candidate", needs_review=True)
    bundle["warnings"] = [*bundle.get("warnings", []), "自动复核仍有待改进项，可让助手按建议继续修订；当前保留为可编辑草稿。"]
    bundle["generation_evidence"]["review_draft"] = {
        "job_id": job["job_id"], "input_revision_id": job["input_revision_id"],
        "status": "needs_review", "requires_review": True,
    }
    payload = {"job_id": job["job_id"], "input_revision_id": job["input_revision_id"],
               "source_document_id": job.get("source_document_id"),
               "qmd": qmd.model_dump(mode="json"), "bundle": bundle}
    from .lesson_context import prerequisite_blocks
    from .qmd import DirectoryConfirmation
    context = store.get(job['source_document_id'])
    prerequisites = []
    if context:
        snapshot = store.revision(job['input_revision_id'])
        context = {**context, "qmd": qmd, "confirmation": DirectoryConfirmation.model_validate(snapshot["confirmation"]) if snapshot.get("confirmation") else None}
        prerequisites = [block.model_dump(mode="json") for block in prerequisite_blocks(context)]
    payload["prerequisite_blocks"] = prerequisites
    store._write_json(_artifact_path(store, job), payload)
    store.update_job(job["job_id"], candidate_available=True, candidate_sha256=_hash(payload),
                     candidate_summary=_summary(bundle))


def _read_review_draft(store, job):
    from .lesson_pipeline import _hash, validate_blueprint, validate_implementation, validate_review
    if job.get("status") != "failed" or job.get("error_code") != "PIPELINE_REVIEW_FAILED" or not job.get("candidate_available"):
        raise AppError(404, "REVIEW_DRAFT_NOT_FOUND", "此任务没有可处理的审核草稿")
    try:
        payload = json.loads(_artifact_path(store, job).read_text(encoding="utf-8"))
        if (_hash(payload) != job.get("candidate_sha256") or payload["job_id"] != job["job_id"]
                or payload["input_revision_id"] != job["input_revision_id"]
                or payload["source_document_id"] != job["source_document_id"]):
            raise ValueError("candidate identity mismatch")
        qmd = QmdDocument.model_validate(payload["qmd"])
        bundle = payload["bundle"]
        evidence = bundle["generation_evidence"]
        _resource_generation_state(bundle)
        plan = evidence["design_blueprint"]
        resources = [resource for resource in bundle["resources"] if resource.get("blueprint_item_id")]
        errors = validate_blueprint(plan, qmd) + validate_implementation({"resources": resources}, qmd, plan["items"])
        if not evidence.get("dry_run"):
            errors.extend(validate_review(evidence["final_review_report"], qmd, plan,
                                          evidence["review_report"] if evidence["revision_report"]["performed"] else None))
        designs = {item["item_id"]: item for item in plan["items"]}
        if errors or any(resource.get("design") != designs[resource["blueprint_item_id"]] for resource in resources):
            raise ValueError("candidate contract mismatch")
        return payload, qmd
    except (OSError, ValueError, TypeError, KeyError, ValidationError) as exc:
        raise AppError(422, "REVIEW_DRAFT_INVALID", "审核草稿证据不完整或校验失败，请重新生成") from exc


@router.get("/generation-jobs/{job_id}/review-draft")
def get_review_draft(job_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    store = _settings_store(request)
    job = store.owned_job(job_id, actor)
    item = store.owned(job["source_document_id"], actor)
    payload, qmd = _read_review_draft(store, job)
    bundle = payload["bundle"]
    dry_run, provider = _resource_generation_state(bundle)
    return {"job_id": job_id, "status": "failed", "candidate_available": True,
            "dry_run": dry_run, "providers": {"qmd_to_resources": provider},
            "input_revision_id": payload["input_revision_id"], "head_revision_id": item.get("head_revision_id"),
            "source_document_version_id": payload["source_document_id"],
            "summary": _summary(bundle), "qmd": qmd.model_dump(mode="json"),
            "qmd_text": serialize_qmd(qmd), "blocks": _frontend_blocks(qmd),
            "prerequisite_blocks": payload.get("prerequisite_blocks", []),
            "resources": bundle["resources"], "resource_warnings": bundle["warnings"],
            "generation_evidence": bundle["generation_evidence"]}


@router.post("/generation-jobs/{job_id}/review-draft", status_code=201)
def load_review_draft(job_id: str, body: LoadReviewDraftRequest, request: Request,
                      actor=Depends(require_roles("teacher", "admin"))):
    store = _settings_write_store(request)
    job = store.owned_job(job_id, actor)
    item = store.owned(job["source_document_id"], actor)
    payload, qmd = _read_review_draft(store, job)
    expected = body.expected_head_revision_id
    with store._lock:
        if expected != job["input_revision_id"] or expected != item.get("head_revision_id"):
            raise AppError(409, "REVISION_CONFLICT", "课程已更新，审核草稿依据旧版本，不能覆盖教师修改")
        if item.get("qmd") is None or _qmd_identity(item["qmd"]) != _qmd_identity(qmd):
            raise AppError(409, "REVISION_CONFLICT", "当前教材与审核草稿依据不一致，请重新生成")
        item["resources"] = _adopt_resources(payload["bundle"], body.accepted_resource_ids)
        dry_run, provider = _resource_generation_state(item["resources"])
        item["dry_run"] = dry_run
        # Preserve how QMD was produced; only the resource stage is being loaded.
        item["providers"] = {**item.get("providers", {}), "qmd_to_resources": provider}
        item["state"] = "resources_review_draft"
        store.new_revision(item, "resources_review_draft", expected)
        return {**_item_view(item), "review_draft_job_id": job_id}


def _qmd_identity(qmd: QmdDocument) -> dict[str, Any]:
    return qmd.model_dump(mode="json")
