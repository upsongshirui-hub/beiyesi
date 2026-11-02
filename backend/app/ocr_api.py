"""OCR 队列的教师端入口（T1.1 落地）。

先前 OCR 只有"引擎 + 命令行工人"：问题页清单（T1.4）教师看得见，却没有"去识别"这个动作，
结果也没法从平台回填 —— 典型"能跑但点不到"。

真教材实测（真实扫描页）：`qwen3-vl-32b-instruct` 产出 **15 块 / 1381 字符 / 约 23.5 秒**，
结构比 `qwen-vl-ocr-latest` 更好；但**两个视觉模型都给不出公式 LaTeX** ——
所以这里的返回**必须说清**"文本可用、公式仍需教师复核"，不假装公式问题已解决。

三条边界：
* **教师触发**：排队是显式动作，平台不自动扫（每次都是真花钱）；
* **原始文件是前提**：上传时平台已保留原件（`{source_id}.source`），排队从它读；
* **不自动改正文**：识别结果写进队列，由教师复核后再并入课件。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Request

from . import ocr_queue
from .core import AppError, require_roles

router = APIRouter(tags=["教材与 QMD"])

WORKER_COMMAND = "python tools/ocr_worker.py"
FORMULA_NOTE = "识别文本可用于整理；公式仍需教师复核（实测两个视觉模型都给不出 LaTeX）"


def _item(request: Request, source_id: str, actor) -> dict[str, Any]:
    from .document_repository import release_document_auth_read
    release_document_auth_read(request)
    store = getattr(request.app.state, "qmd_store", None)
    if store is None:  # pragma: no cover - create_app 一定会挂上
        raise AppError(503, "QMD_STORE_MISSING", "教材存储未初始化")
    item = store.owned(source_id, actor)
    if not item:
        raise AppError(404, "SOURCE_NOT_FOUND", "找不到这份教材")
    return item


def _summary(item: dict[str, Any]) -> dict[str, Any]:
    source = item.get("source")
    summary = getattr(source, "summary", None)
    if summary is None and isinstance(source, dict):
        summary = source.get("summary")
    return summary if isinstance(summary, dict) else {}


def _pages(item: dict[str, Any]) -> list[int]:
    return [int(page) for page in (_summary(item).get("ocr_required_pages") or [])
            if isinstance(page, int)]


def _digest_of_source(item: dict[str, Any]) -> str | None:
    path = Path(str(item.get("path") or ""))
    if not path.exists():
        return None
    return ocr_queue.digest_of(path.read_bytes())


@router.get("/source-documents/{source_id}/ocr-queue")
def read_ocr_queue(source_id: str, request: Request,
                   actor=Depends(require_roles("teacher", "admin"))):
    """这份教材的识别状态：哪些页需要识别、是否已排队、是否已出结果。"""
    settings = request.app.state.settings
    item = _item(request, source_id, actor)
    pages = _pages(item)
    digest = _digest_of_source(item) if pages else None
    queued = bool(digest) and ocr_queue.request_path(digest, settings).exists()
    result = ocr_queue.read_result(digest, settings) if digest else None
    return {"source_document_id": source_id,
            "pages_requiring_ocr": pages,
            "pages_requiring_ocr_count": len(pages),
            "digest": digest,
            "queued": queued,
            "completed": bool(result),
            "recognized_pages": [page.get("page") for page in (result or {}).get("pages") or []],
            "engine": os.getenv("JINKE_OCR_MODEL") or "qwen3-vl-32b-instruct",
            "worker_command": WORKER_COMMAND,
            "formula_note": FORMULA_NOTE,
            "claim": "识别结果需教师复核后再并入课件；平台不自动改写正文。"}


@router.post("/source-documents/{source_id}/ocr-queue", status_code=202)
def enqueue_ocr_queue(source_id: str, request: Request,
                      actor=Depends(require_roles("teacher", "admin"))):
    """把这些扫描页排进识别队列（幂等：同一份文件同一批页只排一次）。"""
    settings = request.app.state.settings
    item = _item(request, source_id, actor)
    pages = _pages(item)
    if not pages:
        return {"source_document_id": source_id, "queued": 0, "pages": [],
                "message": "这份教材没有需要识别的扫描页。",
                "formula_note": FORMULA_NOTE}
    path = Path(str(item.get("path") or ""))
    if not path.exists():
        raise AppError(409, "SOURCE_FILE_MISSING", "原始文件已不在，无法排队识别")
    record = ocr_queue.enqueue(settings, path.read_bytes(), path.name, pages)
    # 与"没有扫描页"分支保持同一形状：`queued` 是**排进队列的页数**（不是状态字符串）。
    return {"source_document_id": source_id, "pages": pages, "queued": len(record.get("pages") or pages),
            "worker_command": WORKER_COMMAND,
            "next_step": "在服务器上运行上面的命令即可开始识别；完成后回来刷新状态。",
            "formula_note": FORMULA_NOTE, **record}


def _normalise_ocr_block(block: dict[str, Any], *, digest: str, page: Any, model: Any,
                         index: int) -> dict[str, Any]:
    """把工具返回的识别块**规整成平台能用的块**。

    工具的形状不保证稳定（不同模型/不同版本），所以这里**只认字段、不认形状**：
    文本取 `text`/`content`，类型取 `block_type`/`type`，认不出来就当段落。
    """
    text = str(block.get("text") or block.get("content") or "").strip()
    raw_type = str(block.get("block_type") or block.get("type") or "paragraph").lower()
    block_type = raw_type if raw_type in {"heading", "paragraph", "formula", "table", "figure"} else "paragraph"
    page_part = f"page{page}" if page is not None else "page?"
    # `source_hash` 契约要求是 sha256（64 位十六进制）—— 就**真算一个**：
    # 对(来源 digest + 页 + 序号 + 文本)取哈希，比塞一个假串诚实，也能用于内容比对。
    fingerprint = hashlib.sha256(f"{digest}:{page_part}:{index}:{text}".encode("utf-8")).hexdigest()
    return {"block_id": f"ocr_{digest[:8]}_{page_part}_{index}",
            "block_type": block_type,
            "text": text,
            "source_anchor": f"{digest[:12]}:{page_part}:ocr",
            "source_hash": fingerprint,
            "ocr_page": page, "ocr_model": model}


@router.post("/source-documents/{source_id}/ocr-queue/apply")
def apply_ocr_queue(source_id: str, request: Request,
                    actor=Depends(require_roles("teacher", "admin"))):
    """把已完成的识别结果**并回教材**（教师确认后触发）。

    三条刻意边界：
    * **只追加**扫描页识别出来的块，带 `source_anchor={digest}:page{n}:ocr` 便于追溯；
    * **不覆盖**原有块、**不改公式**（实测两个视觉模型都给不出 LaTeX → 交教师复核）；
    * **幂等**：同一份结果重复并入不会重复追加（按 `ocr_page + text` 去重）。
    """
    settings = request.app.state.settings
    item = _item(request, source_id, actor)
    digest = _digest_of_source(item)
    if not digest:
        raise AppError(409, "SOURCE_FILE_MISSING", "原始文件已不在，无法并入识别结果")
    result = ocr_queue.read_result(digest, settings)
    if not result:
        raise AppError(409, "OCR_RESULT_NOT_READY", "还没有识别结果：请先在服务器上运行识别工人")
    source = item.get("source")
    existing = list(getattr(source, "blocks", None) or [])
    known = {(entry.get("page"), str(entry.get("text") or ""))
             for entry in (item.get("ocr_applied_blocks") or [])}
    added: list[Any] = []
    for page in result.get("pages") or []:
        for index, block in enumerate(page.get("blocks") or []):
            if not isinstance(block, dict):
                continue
            normalised = _normalise_ocr_block(block, digest=digest, page=page.get("page"),
                                              model=page.get("model"), index=index)
            if not normalised["text"]:
                continue
            if (normalised["ocr_page"], normalised["text"]) in known:
                continue
            known.add((normalised["ocr_page"], normalised["text"]))
            added.append(normalised)
    if added:
        from .qmd import SourceBlock

        merged = existing + [SourceBlock(block_id=entry["block_id"], block_type=entry["block_type"],
                                         text=entry["text"], source_anchor=entry["source_anchor"],
                                         source_hash=entry["source_hash"]) for entry in added]
        if hasattr(source, "blocks"):
            source.blocks = merged
        else:  # pragma: no cover - 域对象一定有 blocks
            source["blocks"] = merged
        item["ocr_applied"] = {"pages": [entry["ocr_page"] for entry in added],
                               "blocks": len(added), "digest": digest}
        # **幂等的依据要落盘**：否则第二次并入会重复追加（按页 + 文本去重）
        item["ocr_applied_blocks"] = [*(item.get("ocr_applied_blocks") or []),
                                      *({"page": entry["ocr_page"], "text": entry["text"]} for entry in added)]
        store = request.app.state.qmd_store
        store.persist(item)
    return {"source_document_id": source_id, "added_blocks": len(added),
            "total_blocks": len(existing) + len(added),
            "pages": sorted({entry["ocr_page"] for entry in added if entry["ocr_page"] is not None}),
            "formula_note": FORMULA_NOTE,
            "next_step": "重新生成课件即可包含这些页；公式请在编辑页复核后再发布。"}


def attach_ocr(app) -> None:
    app.include_router(router, prefix="/api/v1")
