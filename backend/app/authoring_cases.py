# -*- coding: utf-8 -*-
"""通过验收的课件片段案例库（学习闭环的"素材库"）。

只收真实生成且内容/运行检查通过的片段，按教师隔离检索；参考算法通过不等于浏览器或教师验收。
存储为 JSONL：`backend/data/cases/index.jsonl`，每条一个片段，带来源（source/job/时间）。
隐私：只存标题/描述/模板与参数摘要（截断），不存教材全文，不存学生信息。
"""
from __future__ import annotations

import hashlib
import json
import re
from threading import RLock
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

INDEX_FILE = "index.jsonl"
MAX_DESCRIPTION = 300
MAX_PARAMS = 1200
CASE_VERSION = 2
_INDEX_LOCK = RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def cases_dir(storage_dir: Path) -> Path:
    directory = storage_dir / "_cases"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _read_index(storage_dir: Path) -> list[dict[str, Any]]:
    path = cases_dir(storage_dir) / INDEX_FILE
    if not path.is_file():
        return []
    rows = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return []  # Optional design memory must fail closed without blocking creation.
    for line in lines:
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        except ValueError:
            continue
    return rows


def _write_index(storage_dir: Path, rows: list[dict[str, Any]]) -> None:
    path = cases_dir(storage_dir) / INDEX_FILE
    temp = path.with_suffix(".tmp")
    temp.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    temp.replace(path)


def quality_passed(job: dict[str, Any]) -> bool:
    evidence = (job.get("result") or {}).get("generation_evidence") or {}
    review = evidence.get("final_review_report") or {}
    return (job.get("status") == "succeeded"
            and bool(job.get("owner_id")) and bool(job.get("tenant_id"))
            and (job.get("quality_gate") or {}).get("passed") is True
            and evidence.get("dry_run") is False
            and (evidence.get("delivery") or {}).get("content_review_passed") is True
            and review.get("verdict") == "pass" and not review.get("issues")
            and (evidence.get("execution_report") or {}).get("passed") is True)


def index_job_cases(storage_dir: Path, job: dict[str, Any], *, max_cases: int = 8) -> int:
    """把一份通过门禁的课件拆成片段入库；返回新增条数（幂等，按资源去重）。"""
    if not quality_passed(job):
        return 0
    with _INDEX_LOCK:
        return _index_job_cases(storage_dir, job, max_cases=max_cases)


def learn_existing_verified_jobs(storage_dir: Path, jobs: list[dict[str, Any]], *,
                                 owner_id: str | None, tenant_id: str | None) -> int:
    """Bootstrap from this teacher's existing verified courses inside creation.

    Bounded to the latest twenty eligible jobs; idempotent and never consumes
    other teachers' course content or treats prior feedback as approval.
    """
    if not owner_id or not tenant_id:
        return 0
    eligible = [job for job in jobs if job.get("owner_id") == owner_id
                and job.get("tenant_id") == tenant_id and quality_passed(job)]
    eligible.sort(key=lambda job: str(job.get("completed_at") or job.get("created_at") or ""), reverse=True)
    return sum(index_job_cases(storage_dir, job) for job in eligible[:20])


def _index_job_cases(storage_dir: Path, job: dict[str, Any], *, max_cases: int) -> int:
    resources = (job.get("result") or {}).get("resources") or []
    rows = _read_index(storage_dir)
    existing = {(r.get("tenant_id"), r.get("owner_id"), r.get("job_id"), r.get("resource_id"))
                for r in rows if r.get("case_version") == CASE_VERSION}
    evidence = job["result"]["generation_evidence"]
    from .authoring_learning import distill_recipe
    reports = {item.get("item_id"): item for item in evidence["execution_report"].get("items", [])}
    added = 0
    for resource in resources:
        if added >= max_cases:
            break
        if not isinstance(resource, dict):
            continue
        resource_id = str(resource.get("id") or "")
        report = reports.get(resource.get("blueprint_item_id"), {})
        if report.get("status") not in {"passed", "supporting_resource"} or report.get("errors"):
            continue
        key = (job["tenant_id"], job["owner_id"], job["job_id"], resource_id)
        if not resource_id or key in existing:
            continue
        existing.add(key)
        case_id = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16]
        params = resource.get("params")
        rows.append({
            "case_version": CASE_VERSION, "tenant_id": job["tenant_id"], "owner_id": job["owner_id"],
            "case_id": case_id, "job_id": job.get("job_id"), "resource_id": resource_id,
            "source_document_id": job.get("source_document_id"),
            "template": resource.get("template_id") or resource.get("type"),
            "type": resource.get("type"), "title": str(resource.get("title") or "")[:120],
            "description": str(resource.get("description") or "")[:MAX_DESCRIPTION],
            "params_summary": json.dumps(params, ensure_ascii=False)[:MAX_PARAMS] if params else "",
            "quality_total": (job.get("quality_gate") or {}).get("total"),
            "validation": {"content_review": "pass", "execution_status": report["status"],
                           "tested_runtime": report.get("tested_runtime"),
                           "browser_ui_tested": report.get("browser_ui_tested") is True,
                           "teacher_confirmed": False},
            "authoring_skill": evidence.get("authoring_skill"),
            "design_recipe": distill_recipe(resource),
            "indexed_at": _now(),
        })
        added += 1
    if added:
        _write_index(storage_dir, rows)
    return added


def search_cases(storage_dir: Path, *, owner_id: str | None = None, tenant_id: str | None = None,
                 template: str | None = None, query: str = "",
                 limit: int = 5, content_features: set[str] | None = None) -> list[dict[str, Any]]:
    """按模板 + 关键词检索片段（确定性、离线）。"""
    if not owner_id or not tenant_id:
        return []
    words = re.findall(r"[a-z0-9_-]+|[一-鿿]+", str(query or "").lower()[:1000])
    tokens = set()
    for word in words:
        if re.fullmatch(r"[一-鿿]+", word) and len(word) > 2:
            tokens.update(word[i:i+2] for i in range(len(word)-1))
        else:
            tokens.add(word)
    scored = []
    source_states = {}
    for row in _read_index(storage_dir):
        if (row.get("revoked_at") or row.get("case_version") != CASE_VERSION or row.get("owner_id") != owner_id
                or row.get("tenant_id") != tenant_id):
            continue
        if template and row.get("template") != template:
            continue
        source_id = str(row.get("source_document_id") or "")
        if source_id not in source_states:
            # Consult persisted source state as well as revocations: an index
            # write may fail after the teacher's correction was already saved.
            state = {}
            if re.fullmatch(r"src_[A-Za-z0-9_-]+", source_id):
                path = storage_dir / (source_id + ".json")
                try:
                    if path.is_file():
                        state = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    state = {"deleted_at": "unreadable"}
            source_states[source_id] = state
        state = source_states[source_id]
        changes = ((state.get("resources") or {}).get("generation_evidence") or {}).get("teacher_changes") or {}
        if state.get("deleted_at") or changes.get("requires_review"):
            continue
        haystack = f"{row.get('title') or ''} {row.get('description') or ''}".lower()
        score = sum(word in haystack for word in tokens)
        matched_features = set((row.get("design_recipe") or {}).get("content_features", [])) & (content_features or set())
        # Generic 'algorithm/figure/comparison' alone does not justify transfer.
        strong = matched_features & {"time_series", "model_relation", "text_corpus", "text_terms", "propagation", "network", "matrix"}
        if strong:
            score += 2 * len(strong)
        if tokens and score == 0:
            continue
        scored.append((score, row.get("case_id") or "", row))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [row for _, _, row in scored[:max(0, min(limit, 20))]]


def planning_examples(storage_dir: Path, *, owner_id: str | None, tenant_id: str | None,
                      query: str, max_chars: int = 6500, blocks: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Bounded reference data with snapshot hashes for reproducible planning."""
    examples = []
    from .interaction_planner import profile_blocks
    features = profile_blocks(blocks or [])["features"]
    for row in search_cases(storage_dir, owner_id=owner_id, tenant_id=tenant_id, query=query, limit=3, content_features=features):
        item = {key: row.get(key) for key in ("case_id", "template", "title", "description",
                                            "params_summary", "validation", "authoring_skill", "design_recipe")}
        item["snapshot_sha256"] = hashlib.sha256(
            json.dumps(item, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if len(json.dumps(examples + [item], ensure_ascii=False)) <= max_chars:
            examples.append(item)
    return examples


def invalidate_resource_cases(storage_dir: Path, *, owner_id: str, tenant_id: str,
                              source_document_id: str, resource_id: str) -> int:
    """A teacher correction withdraws earlier snapshots until a new review passes."""
    changed = 0
    with _INDEX_LOCK:
        rows = _read_index(storage_dir)
        for row in rows:
            if (row.get("owner_id") == owner_id and row.get("tenant_id") == tenant_id
                    and row.get("source_document_id") == source_document_id
                    and row.get("resource_id") == resource_id and not row.get("revoked_at")):
                row.update(revoked_at=_now(), revoked_reason="teacher_edit_requires_review")
                changed += 1
        if changed:
            _write_index(storage_dir, rows)
    return changed
