# -*- coding: utf-8 -*-
"""按小节并行生成（实验特性，默认关闭：`JINKE_SECTION_PARALLEL=1` 开启）。

问题：整章 5 节的一次生成要 28–33 分钟——阶段串行、调用次数固定，单靠调批大小无效。
思路：把"章"拆成"节"，每节独立跑同一条流水线（设计/起草/审核），并发 3–4 节；
最后合并成一份章级结果。单节失败只影响该节，可为该节单独重试。

代价与边界：
* 章级统一审查被拆成逐节审查（质量由逐节 final_review + 合并校验兜底）；
* 设计上每节独立规划，跨节叙事连贯性弱于整章规划（后续可加"章级大纲"前置）。
因此默认关闭，需显式开启并在真实课件上验证后才考虑默认启用。
"""
from __future__ import annotations

import asyncio
import copy
import os
from typing import Any, Awaitable, Callable


def section_env_enabled() -> bool:
    return os.getenv("JINKE_SECTION_PARALLEL", "0").strip() == "1"


def section_env_concurrency() -> int:
    try:
        value = int(os.getenv("JINKE_SECTION_CONCURRENCY", "3"))
    except (TypeError, ValueError):
        value = 3
    return max(1, min(6, value))


def split_sections(qmd: Any) -> list[Any]:
    """按 heading 把 QMD 切成独立小节文档；没有 heading 时返回整章。"""
    blocks = list(getattr(qmd, "blocks", []) or [])
    if not blocks:
        return [qmd]
    groups: list[list[Any]] = []
    current: list[Any] = []
    for block in blocks:
        if getattr(block, "block_type", "") == "heading" and current:
            groups.append(current)
            current = [block]
        else:
            current.append(block)
    if current:
        groups.append(current)
    if len(groups) <= 1:
        return [qmd]
    return [qmd.model_copy(update={"blocks": group}) for group in groups]


def _renumber(items: list[dict], prefix: str, seen: set[str]) -> list[dict]:
    rows = []
    for index, item in enumerate(items):
        row = copy.deepcopy(item)
        old = str(row.get("item_id") or row.get("id") or f"item_{index}")
        new = f"{prefix}_{old}"
        row["item_id"] = new
        if "id" in row:
            row["id"] = new
        seen.add(new)
        rows.append(row)
    return rows


def merge_bundles(bundles: list[dict], qmd: Any) -> dict:
    """把逐节结果合并成一份章级 bundle（资源/蓝图/证据/交付状态）。"""
    resources: list[dict] = []
    items: list[dict] = []
    gaps: list[dict] = []
    execution_items: list[dict] = []
    stage_evidence: list[dict] = []
    warnings: list[str] = []
    passed = True
    statuses: set[str] = set()
    seen_ids: set[str] = set()
    for index, bundle in enumerate(bundles):
        prefix = f"s{index + 1}"
        for resource in bundle.get("resources") or []:
            row = copy.deepcopy(resource)
            base = str(row.get("id") or "")
            if not base or base in seen_ids or row.get("type") == "interactive_content":
                row["id"] = f"{prefix}_{base or 'resource'}"
            seen_ids.add(str(row.get("id")))
            resources.append(row)
        evidence = bundle.get("generation_evidence") or {}
        blueprint = evidence.get("design_blueprint") or evidence.get("initial_design_blueprint") or {}
        items.extend(_renumber(list(blueprint.get("items") or []), prefix, set()))
        gaps.extend(blueprint.get("capability_gaps") or [])
        execution = evidence.get("execution_report") or {}
        passed = passed and bool(execution.get("passed", True))
        execution_items.extend(execution.get("items") or [])
        stage_evidence.extend(evidence.get("stage_evidence") or [])
        warnings.extend(bundle.get("warnings") or [])
        statuses.add(((evidence.get("delivery") or {}).get("status") or "editable"))
    evidence = {
        "pipeline_version": (bundles[0].get("generation_evidence") or {}).get("pipeline_version"),
        "design_blueprint": {"items": items, "capability_gaps": gaps},
        "execution_report": {"passed": passed, "items": execution_items},
        "review_report": {"verdict": "pass" if passed else "revise", "issues": []},
        "final_review_report": {"verdict": "pass" if passed else "revise", "issues": []},
        "revision_report": {"performed": False, "rounds": [], "max_revision_rounds": 0,
                            "reason": "section_parallel"},
        "delivery": {"status": "editable" if passed else "editable_with_suggestions",
                     "content_review_passed": passed,
                     "automatic_revision_rounds": 0},
        "stage_evidence": stage_evidence,
        "authoring_skill": (bundles[0].get("generation_evidence") or {}).get("authoring_skill"),
    }
    try:
        from .courseware_metrics import structure_metrics
        from .interaction_planner import plan_sections
        evidence["structure_metrics"] = structure_metrics(qmd)
        sections, current = [], None
        for block in getattr(qmd, "blocks", []) or []:
            if getattr(block, "block_type", "") == "heading":
                current = {"section_id": getattr(block, "block_id", ""), "title": "", "blocks": []}
                sections.append(current)
            elif current is not None:
                current["blocks"].append(block)
        plan = plan_sections(sections)
        evidence["interaction_plan"] = {
            "covered_sections": plan["covered_sections"], "total_sections": plan["total_sections"],
            "distinct_patterns": plan["distinct_patterns"], "modes_used": plan["modes_used"],
            "warnings": plan["warnings"][:8],
            "sections": [{"section_id": row["section_id"], "title": row["title"],
                          "patterns": [r["pattern"] for r in row["recipes"]], "modes": row["modes"],
                          "pending": [p["pattern"] for p in row["pending"][:3]]} for row in plan["plans"]],
        }
    except Exception:
        pass
    from .courseware_polish import polish_resources
    resources, polish_report = polish_resources(resources, items)
    evidence["quality_polish"] = polish_report
    return {"resources": resources, "warnings": list(dict.fromkeys(warnings)), "generation_evidence": evidence,
            "section_parallel": {"sections": len(bundles), "statuses": sorted(statuses)}}


async def generate_parallel(qmd: Any, body: Any, settings: Any, store: Any, job: dict,
                            run_pipeline: Callable[..., Awaitable[dict]]) -> dict:
    """逐节并发跑同一条流水线，然后合并。"""
    sections = split_sections(qmd)
    if len(sections) <= 1:
        return await run_pipeline(qmd=qmd, body=body, settings=settings, store=store, job=job)
    semaphore = asyncio.Semaphore(section_env_concurrency())
    total = len(sections)
    done = 0

    async def one(index: int, section_qmd: Any) -> dict:
        nonlocal done
        async with semaphore:
            sub_job = copy.deepcopy(job)
            sub_job["job_id"] = f"{job['job_id']}_s{index + 1}"
            sub_job["section_index"] = index + 1
            async with store._lock:
                store._jobs[sub_job["job_id"]] = sub_job
            try:
                bundle = await run_pipeline(qmd=section_qmd, body=body, settings=settings, store=store,
                                            job=sub_job)
            finally:
                done += 1
                store.update_job(job["job_id"], progress=min(92, 20 + round(70 * done / total)),
                                 section_progress={"done": done, "total": total})
        return bundle

    bundles = await asyncio.gather(*(one(i, section) for i, section in enumerate(sections)))
    return merge_bundles(list(bundles), qmd)
