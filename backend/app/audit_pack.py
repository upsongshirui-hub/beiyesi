# -*- coding: utf-8 -*-
"""课程审计包与质量评分卡接口（差异化能力：可审计的课件生产线）。

为什么值得单独做一个包：平台已经能生成、审查、发布课程，但这些证据散在
QMD 版本、资源生成 job、审查结论、讲解记录、用量记录里。教研/督导/归档需要的
不是"再播放一遍课"，而是一份**可以带走、可以比对、可以校验是否被改过**的证据：

* 来源：教材文件名 + SHA-256 + 版本
* 结构：QMD 契约版本、块数量、小节数
* 资源：每个活动绑定的正文块、模板、是否真跑过
* 审核：阻断项/已确认项、终审结论
* 讲解：指纹是否过期、配音句数
* 成本：token 用量（配置单价表时附金额）
* 质量：离线评分卡（`courseware_scorecard`，不调模型、可回归）
* 封印：除时间戳与封印本身外的规范 JSON 的 SHA-256，改一个字节就会变

与 OpenMAIC 的区别：他们强在课堂体验与多智能体；我们把这些**教学过程证据**
做成可审计交付物，这是学校/教研场景真正需要、而纯 AI 课堂产品通常不提供的。
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import zipfile

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from .core import AppError, require_roles
from .pricing import cost_amount, price_table

router = APIRouter(tags=["课程审计"])

AUDIT_FORMAT = "jinke-audit-v1"
AUDIT_SCHEMA_VERSION = 1


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _store(request: Request):
    store = getattr(request.app.state, "qmd_store", None)
    if store is None:
        raise AppError(503, "STORE_UNAVAILABLE", "课件存储尚未就绪，请稍后重试。")
    return store


def _owned_item(request: Request, actor, source_id: str) -> dict[str, Any]:
    return _store(request).owned(source_id, actor)


def _qmd_dict(item: dict[str, Any]) -> dict[str, Any]:
    qmd = item.get("qmd")
    if qmd is None:
        return {}
    if hasattr(qmd, "model_dump"):
        return qmd.model_dump(mode="json")
    return qmd if isinstance(qmd, dict) else {}


def _resources(item: dict[str, Any]) -> list[dict[str, Any]]:
    payload = item.get("resources") or {}
    rows = payload.get("resources") if isinstance(payload, dict) else None
    return [row for row in (rows or []) if isinstance(row, dict)]


def _evidence(item: dict[str, Any]) -> dict[str, Any]:
    payload = item.get("resources") or {}
    return (payload.get("generation_evidence") if isinstance(payload, dict) else None) or {}


def _source_meta(item: dict[str, Any]) -> dict[str, Any]:
    source = item.get("source")
    if source is None:
        return {}
    if hasattr(source, "model_dump"):
        source = source.model_dump(mode="json")
    return {
        "filename": source.get("filename"),
        "sha256": source.get("source_sha256") or source.get("sha256"),
        "version_id": source.get("source_document_version_id") or source.get("version_id"),
        "uploaded_at": source.get("uploaded_at") or source.get("created_at"),
        "head_revision_id": item.get("head_revision_id"),
    }


def _tenant_jobs(store, tenant_id: str, owner_id: str, source_id: str) -> list[dict[str, Any]]:
    jobs = [job for job in list(getattr(store, "_jobs", {}).values())
            if job.get("tenant_id") == tenant_id
            and job.get("owner_id") == owner_id
            and job.get("source_document_id") == source_id]
    jobs.sort(key=lambda job: str(job.get("created_at") or ""))
    return jobs


def _latest_succeeded(jobs: list[dict[str, Any]], operation: str) -> dict[str, Any] | None:
    for job in reversed(jobs):
        if job.get("operation") == operation and job.get("status") == "succeeded":
            return job
    return None


def _usage_summary(jobs: list[dict[str, Any]], settings) -> dict[str, Any]:
    input_tokens = output_tokens = 0
    for job in jobs:
        for record in job.get("usage") or []:
            if not isinstance(record, dict):
                continue
            input_tokens += int(record.get("input_tokens") or 0)
            output_tokens += int(record.get("output_tokens") or 0)
    summary = {
        "jobs": len(jobs),
        "succeeded": sum(1 for job in jobs if job.get("status") == "succeeded"),
        "failed": sum(1 for job in jobs if job.get("status") == "failed"),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
        "cost_cny": None,
    }
    # 单价表由运营方维护；没配就只给 token 数，绝不猜价格。
    try:
        price = price_table(settings)
    except AppError:
        price = None
    if price:
        try:
            summary["cost_cny"] = round(cost_amount(input_tokens, output_tokens, price), 4)
        except (KeyError, TypeError, ValueError):
            summary["cost_cny"] = None
    return summary


def _review_block(item: dict[str, Any]) -> dict[str, Any]:
    from .course_publication import unacknowledged_blockers

    blockers = unacknowledged_blockers(item, [])
    evidence = _evidence(item)
    review = evidence.get("review") or evidence.get("final_review") or {}
    return {
        "review_draft_present": "review_draft" in evidence,
        "unacknowledged_blockers": blockers,
        "blocker_count": len(blockers),
        "final_verdict": review.get("verdict") if isinstance(review, dict) else None,
        "issues": len((review.get("issues") or [])) if isinstance(review, dict) else 0,
    }


def _resources_block(item: dict[str, Any]) -> list[dict[str, Any]]:
    # 执行证据的形状由 lesson_pipeline 写入：execution_report.items[].item_id
    report = (_evidence(item).get("execution_report") or {}) if isinstance(_evidence(item), dict) else {}
    executed = {str(row.get("item_id")) for row in (report.get("items") or [])
                if isinstance(row, dict) and row.get("item_id")}
    rows = []
    for resource in _resources(item):
        resource_id = str(resource.get("id") or "")
        rows.append({
            "id": resource_id,
            "type": resource.get("type"),
            "title": (resource.get("title") or "")[:120],
            "template": resource.get("template_id") or resource.get("template"),
            "source_block_id": resource.get("source_block_id"),
            "status": resource.get("status"),
            "origin": resource.get("origin"),
            "executed": resource_id in executed if executed else None,
        })
    return rows


def _narration_block(request: Request, actor, source_id: str, item: dict[str, Any]) -> dict[str, Any]:
    from .narration import _section_entries
    from .document_repository import narration_store_for
    store = narration_store_for(request.app)
    try:
        entries = {entry["section_block_id"]: entry for entry in _section_entries(item)}
    except AppError:
        # 还没生成 QMD 时也允许导出审计包（只是没有讲解对照），不要用 409 卡住入口。
        entries = {}
    records = []
    for record in store.list_for(actor, source_id):
        entry = entries.get(record.get("section_block_id")) or {}
        scenes = record.get("scenes") or []
        sentences = [sentence for scene in scenes for sentence in (scene.get("sentences") or [])]
        records.append({
            "id": record.get("id"),
            "section_block_id": record.get("section_block_id"),
            "status": record.get("status"),
            "stale": bool(entry) and entry.get("fingerprint") != record.get("content_fingerprint"),
            "scenes": len(scenes),
            "sentences": len(sentences),
            "dubbed": sum(1 for sentence in sentences if sentence.get("audio_hash")),
        })
    return {
        "records": records,
        "ready": sum(1 for row in records if row["status"] == "ready"),
        "stale": sum(1 for row in records if row["stale"]),
        "dubbed_sentences": sum(row["dubbed"] for row in records),
    }


def _scorecard_block(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    job = _latest_succeeded(jobs, "qmd_to_resources")
    if job is None:
        return {"available": False, "reason": "还没有成功的资源生成任务可打分"}
    try:
        from .courseware_scorecard import score_job

        report = score_job(job)
    except Exception as error:  # noqa: BLE001 —— 评分卡不能阻断审计包
        return {"available": False, "reason": f"评分卡计算失败：{type(error).__name__}"}
    return {
        "available": True,
        "version": report.get("scorecard_version"),
        "job_id": report.get("job_id"),
        "total": report.get("total"),
        "grade": report.get("grade"),
        "blocked": report.get("blocked"),
        "dimensions": [{"id": row.get("id"), "label": row.get("label"),
                        "score": row.get("score"), "max": row.get("max")}
                       for row in (report.get("dimensions") or [])],
        "recommendations": (report.get("recommendations") or [])[:6],
    }


def _canonical(payload: dict[str, Any]) -> bytes:
    body = {key: value for key, value in payload.items() if key not in {"generated_at", "seal"}}
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _seal(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload)).hexdigest()


def build_audit_pack(request: Request, actor, source_id: str) -> dict[str, Any]:
    item = _owned_item(request, actor, source_id)
    qmd = _qmd_dict(item)
    blocks = qmd.get("blocks") or []
    sections = _section_entries_of(item)
    jobs = _tenant_jobs(_store(request), actor.tenant_id, actor.id, source_id)
    settings = request.app.state.settings
    pack: dict[str, Any] = {
        "format": AUDIT_FORMAT,
        "schema_version": AUDIT_SCHEMA_VERSION,
        "generated_at": _utc_iso(),
        "platform": {"name": "贝叶斯", "api_version": "0.1.0"},
        "tenant_id": actor.tenant_id,
        "teacher": {"member_id": actor.id, "display_name": getattr(actor, "display_name", None)},
        "source": _source_meta(item),
        "qmd": {
            "schema": qmd.get("schema"),
            "schema_version": qmd.get("schema_version"),
            "course_title": qmd.get("course_title"),
            "chapter_title": qmd.get("chapter_title"),
            "blocks": len(blocks),
            "sections": len(sections),
            "head_revision_id": item.get("head_revision_id"),
        },
        "resources": _resources_block(item),
        "review": _review_block(item),
        "narration": _narration_block(request, actor, source_id, item),
        "usage": _usage_summary(jobs, settings),
        "scorecard": _scorecard_block(jobs),
    }
    # 先写算法说明再算封印：否则封印会漏掉 seal_algorithm，第三方校验必然不一致。
    pack["seal_algorithm"] = "sha256(canonical-json, excluding generated_at and seal)"
    pack["seal"] = _seal(pack)
    return pack


def _section_entries_of(item: dict[str, Any]) -> list[dict[str, Any]]:
    from .narration import _section_entries

    try:
        return _section_entries(item)
    except AppError:
        return []


VERIFIER_SCRIPT = "\n".join([
    '# -*- coding: utf-8 -*-',
    '"""校验贝叶斯课程审计包的封印（只需要 Python 标准库）。',
    '',
    '用法：python verify_seal.py audit-pack.json',
    '"""',
    'import hashlib',
    'import json',
    'import sys',
    '',
    'path = sys.argv[1] if len(sys.argv) > 1 else "audit-pack.json"',
    'with open(path, encoding="utf-8") as handle:',
    '    data = json.load(handle)',
    'seal = data.pop("seal", None)',
    'data.pop("generated_at", None)',
    'body = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")',
    'actual = hashlib.sha256(body).hexdigest()',
    'print("expected:", seal)',
    'print("actual:  ", actual)',
    'print("OK 封印一致" if seal == actual else "FAIL 内容已被修改")',
    'raise SystemExit(0 if seal == actual else 1)',
    '',
]) + "\n"


def _summary_markdown(pack: dict[str, Any]) -> str:
    source = pack.get("source") or {}
    qmd = pack.get("qmd") or {}
    usage = pack.get("usage") or {}
    score = pack.get("scorecard") or {}
    lines = [
        "# 课程审计摘要",
        "",
        f"- 导出时间：{pack.get('generated_at')}",
        f"- 教师：{(pack.get('teacher') or {}).get('display_name') or ''}",
        f"- 教材：{source.get('filename') or ''}",
        f"- 教材 SHA-256：`{source.get('sha256') or ''}`",
        f"- 章节：{qmd.get('chapter_title') or ''}（{qmd.get('blocks')} 个正文块 / {qmd.get('sections')} 个小节）",
        "",
        "## 资源与溯源",
        "",
        "| 资源 | 类型 | 模板 | 绑定正文块 | 已执行 |",
        "|---|---|---|---|---|",
    ]
    for row in pack.get("resources") or []:
        lines.append("| {} | {} | {} | `{}` | {} |".format(
            row.get("title") or row.get("id"), row.get("type") or "", row.get("template") or "-",
            row.get("source_block_id") or "-",
            "是" if row.get("executed") else ("-" if row.get("executed") is None else "否")))
    review = pack.get("review") or {}
    lines += ["", "## 审核", "",
              f"- 终审结论：{review.get('final_verdict') or '未记录'}",
              f"- 未确认阻断项：{review.get('blocker_count', 0)}",
              f"- 终审问题数：{review.get('issues', 0)}"]
    for blocker in review.get("unacknowledged_blockers") or []:
        lines.append(f"  - {blocker.get('code') or blocker.get('id') or blocker}")
    narration = pack.get("narration") or {}
    lines += ["", "## 讲解", "",
              f"- 已确认：{narration.get('ready', 0)} 条；过期（不会发布）：{narration.get('stale', 0)} 条；"
              f"已配音句数：{narration.get('dubbed_sentences', 0)}"]
    lines += ["", "## 用量", "",
              f"- 任务 {usage.get('jobs', 0)} 个（成功 {usage.get('succeeded', 0)} / 失败 {usage.get('failed', 0)}）",
              f"- token：{usage.get('total_tokens', 0)}",
              f"- 金额：{usage.get('cost_cny') if usage.get('cost_cny') is not None else '未配置单价表'}"]
    lines += ["", "## 质量评分卡", ""]
    if score.get("available"):
        lines += [f"- 总分：**{score.get('total')} / 100**（{score.get('grade')}，{score.get('version')}）", "",
                  "| 维度 | 得分 |", "|---|---|"]
        for dim in score.get("dimensions") or []:
            lines.append(f"| {dim.get('label')} | {dim.get('score')} / {dim.get('max')} |")
        if score.get("recommendations"):
            lines += ["", "改进建议："]
            lines += [f"- {item}" for item in score["recommendations"]]
    else:
        lines.append(f"- 暂不可用：{score.get('reason') or '没有可评分的成功任务'}")
    lines += ["", "## 封印", "",
              f"- 算法：{pack.get('seal_algorithm')}",
              f"- 封印：`{pack.get('seal')}`",
              "",
              "复核方式：解压后运行 `python verify_seal.py audit-pack.json`，输出 `OK 封印一致` 即未被改动。"]
    return "\n".join(lines) + "\n"


def audit_pack_zip(pack: dict[str, Any]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("audit-pack.json", json.dumps(pack, ensure_ascii=False, indent=2))
        archive.writestr("审计摘要.md", _summary_markdown(pack))
        archive.writestr("verify_seal.py", VERIFIER_SCRIPT)
    return buffer.getvalue()


@router.get("/source-documents/{source_id}/audit-pack")
def audit_pack(source_id: str, request: Request, format: str = "json",
               actor=Depends(require_roles("teacher", "admin"))):
    """导出可归档、可校验的课程审计包。

    `?format=zip` 额外附一份人读摘要与独立校验脚本（仅标准库），便于教研/督导离线复核。
    """
    if format not in {"json", "zip"}:
        raise AppError(422, "AUDIT_FORMAT_UNSUPPORTED", "审计包只支持 json 或 zip 格式。")
    pack = build_audit_pack(request, actor, source_id)
    if format == "json":
        return pack
    return Response(audit_pack_zip(pack), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="jinke-audit-{source_id}.zip"',
        "Cache-Control": "no-store",
    })


@router.get("/source-documents/{source_id}/quality-scorecard")
def quality_scorecard(source_id: str, request: Request,
                      actor=Depends(require_roles("teacher", "admin"))):
    """课程质量评分卡：离线、确定性、可回归（不调模型）。"""
    item = _owned_item(request, actor, source_id)
    jobs = _tenant_jobs(_store(request), actor.tenant_id, actor.id, source_id)
    block = _scorecard_block(jobs)
    block.update({"source_document_id": source_id,
                  "qmd_blocks": len(_qmd_dict(item).get("blocks") or [])})
    return block
