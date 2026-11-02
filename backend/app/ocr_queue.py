"""扫描页 OCR 队列（T1.1 接线）。

**为什么是"队列 + 命令行工人"而不是平台内部直调**：平台的 Web 进程树里驱动不了 DSH
（`initialize` 超时，实测；命令行同一调用成功），所以"需要 DSH 的那个动作"必须在**进程外**做。
队列就是这两者之间的接口：

    平台：enqueue(pdf_bytes, filename, pages)  →  queue/<内容哈希>.pdf + <内容哈希>.request.json
    工人：tools/ocr_worker.py（命令行）        →  queue/<内容哈希>.result.json
    平台：read_result(digest) / blocks_for()   →  重新解析时把扫描页内容并进课本

* **按内容哈希做键**：同一份 PDF 重复上传不会重复计费；解析器也能用自己手里的字节直接查到结果。
* **结果文件是唯一真源**：请求文件处理完会被改名成 `.done.json`，避免重复调用模型。
* 队列目录在 `backend/data/` 下（已被 gitignore），不进版本库。
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from .core import AppError

QUEUE_DIR_NAME = "ocr-queue"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _resolve(value: str | Path) -> Path:
    """相对路径一律**相对仓库根**解析 —— 否则平台与工人的 cwd 不同就会指向两个目录。"""
    path = Path(value)
    return path if path.is_absolute() else (REPO_ROOT / path).resolve()


def digest_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dir(settings) -> Path:
    return _resolve(getattr(settings, "ocr_queue_dir", "./backend/data/ocr-queue"))


def request_path(digest: str, settings) -> Path:
    return _dir(settings) / f"{digest}.request.json"


def result_path(digest: str, settings=None) -> Path:
    """结果文件路径。settings 省略时按默认目录（工人与平台共用同一约定）。"""
    base = _dir(settings) if settings is not None else _resolve("./backend/data/ocr-queue")
    return base / f"{digest}.result.json"


def write_result(digest: str, payload: dict[str, Any], settings=None) -> Path:
    path = result_path(digest, settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def enqueue(settings, pdf_bytes: bytes, filename: str, pages: list[int]) -> dict[str, Any]:
    """把待识别件排进队列。已有结果或已在队列里就**不重复排**（避免重复计费）。"""
    if not pdf_bytes:
        raise AppError(422, "OCR_QUEUE_EMPTY", "没有可排队的文件内容")
    wanted = sorted({int(page) for page in pages if int(page) > 0})
    if not wanted:
        raise AppError(422, "OCR_QUEUE_NO_PAGES", "没有指定需要识别的页")
    directory = _dir(settings)
    directory.mkdir(parents=True, exist_ok=True)
    digest = digest_of(pdf_bytes)
    pdf_path = directory / f"{digest}.pdf"
    if not pdf_path.is_file():
        pdf_path.write_bytes(pdf_bytes)
    if result_path(digest, settings).is_file():
        return {"digest": digest, "status": "done", "pages": wanted}
    if not request_path(digest, settings).is_file():
        request_path(digest, settings).write_text(
            json.dumps({"filename": filename, "pages": wanted, "queued_at": time.time()},
                       ensure_ascii=False), encoding="utf-8")
    return {"digest": digest, "status": "queued", "pages": wanted,
            "worker": "tools/ocr_worker.py"}


def read_result(digest: str, settings=None) -> dict[str, Any] | None:
    path = result_path(digest, settings)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def status(settings) -> dict[str, Any]:
    """给教师/运维看的队列概况：几件待识别、几件已完成。"""
    directory = _dir(settings)
    if not directory.is_dir():
        return {"directory": str(directory), "pending": 0, "done": 0, "worker": "tools/ocr_worker.py"}
    pending = len([item for item in directory.glob("*.request.json")])
    done = len([item for item in directory.glob("*.result.json")])
    return {"directory": str(directory), "pending": pending, "done": done,
            "worker": "tools/ocr_worker.py",
            "note": "平台不能在自己的进程树里驱动 DSH，所以识别这一步要在命令行跑一次工人"}


def blocks_for(pdf_bytes: bytes, settings=None) -> list[dict[str, Any]]:
    """按 PDF 内容查已完成的识别结果，返回**按页**的块列表（供解析器合并）。"""
    result = read_result(digest_of(pdf_bytes), settings)
    if not result:
        return []
    blocks: list[dict[str, Any]] = []
    for page in result.get("pages") or []:
        for block in page.get("blocks") or []:
            if isinstance(block, dict):
                blocks.append({**block, "ocr_page": page.get("page"), "ocr_model": page.get("model")})
    return blocks
