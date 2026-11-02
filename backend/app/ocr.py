"""页面 OCR 通道（T1.1）：平台 → DSH → MCP 工具 → 百炼 VL。

平台**不直连百炼**——用户已定"平台用 DSH，由 DSH 去调百炼"。所以这里只做三件事：

1. 调 `tools/mcp/ocr_bridge.mjs`（它驱动 DSH 的 SDK stdio 协议，把 MCP 工具的 JSON
   结果原样带回来）；
2. 把返回的块落成**平台自己的块形状**，供 ② 与 ③ 直接消费（G1 能力插件化）；
3. **如实报错**：桥挂了、输出不是 JSON、块数为 0、输入是 PDF——都不许静默变成"成功但为空"。

两条来自实测的硬事实（都已写成守卫或注释）：

* **百炼不接受 PDF**：把 PDF 当 `image_url` 发过去会得到
  `400 InternalError.Algo.InvalidParameter: The image format is illegal and cannot be opened`。
  所以扫描 PDF **必须先栅格化成图片**；在栅格化接入前，传 PDF 直接给出明确错误，
  而不是让它跑到模型那里再失败。
* **OCR 结果一律 `needs_review=True`**：OCR 会看错字、看错符号，不能像电子版那样默认可信。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .core import AppError
from .mcp_client import call_tool, transport

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIDGE = REPO_ROOT / "tools" / "mcp" / "ocr_bridge.mjs"
OCR_SERVER = REPO_ROOT / "tools" / "mcp" / "ocr_server.mjs"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
# 与 tools/mcp/ocr_server.mjs 的输出契约一致。
BLOCK_TYPES = {"heading", "paragraph", "formula", "table"}


def ocr_status() -> dict[str, Any]:
    """只读状态：桥是否就位、能否运行。供 /generation-capabilities 之类使用。"""
    return {"bridge": str(BRIDGE.relative_to(REPO_ROOT)).replace("\\", "/"),
            "execution_transport": transport(), "dsh_bridge": "tools/dsh/runtime.mjs",
            "bridge_present": BRIDGE.is_file(),
            "accepts": sorted(IMAGE_SUFFIXES),
            "rejects": [".pdf"],
            "pdf_note": "百炼不接受 PDF（实测 400）；扫描 PDF 需先栅格化成图片"}


def run_ocr(path: str | Path, *, model: str | None = None, timeout: int = 300) -> dict[str, Any]:
    """对**一页图片**跑 OCR，返回桥给的结构化结果（含 blocks）。"""
    target = Path(path)
    if not target.is_file():
        raise AppError(422, "OCR_FILE_MISSING", "找不到要识别的页面文件", {"path": str(target)})
    if target.suffix.lower() == ".pdf":
        # 实测（2026-10-09）：把 PDF 当图片发 → `400 The image format is illegal`；
        # 按官方"PDF 理解"的形状发 `{type:"file", file_data, filename}`（并已把端点换成
        # 工作空间专属的 `ws-…cn-beijing.maas.aliyuncs.com/compatible-mode/v1`）→
        # `400 Invalid value: file. Supported values are: 'text','image_url','video_url' and 'video'`。
        # 即**我们这条链路上 PDF 理解不可用**，所以先栅格化再识别。
        raise AppError(422, "OCR_NEEDS_RASTERIZATION",
                       "扫描 PDF 需要先按页转成图片再识别"
                       "（已实测：本链路不接受 PDF——百炼把 PDF 当图片会 400，"
                       "而 PDF 理解所需的 file 类型在兼容端点上被拒）",
                       {"path": str(target), "accepts": sorted(IMAGE_SUFFIXES)})
    if target.suffix.lower() != ".pdf":
        # 所有工具请求由统一调度器按执行通道处理。
        result = call_tool(OCR_SERVER, "parse_page",
                           {"path": str(target), **({"model": model} if model else {})},
                           timeout=timeout)
        if not isinstance(result.get("blocks"), list) or not result["blocks"]:
            raise AppError(503, "OCR_EMPTY_RESULT", "这一页没有识别出任何内容",
                           {"file": str(target), "model": result.get("model")})
        return result


def _parse_bridge_output(stdout: str) -> dict[str, Any]:
    text = (stdout or "").strip()
    if not text:
        raise AppError(503, "OCR_BRIDGE_NO_OUTPUT", "OCR 桥没有输出")
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise AppError(503, "OCR_BRIDGE_INVALID_OUTPUT", "OCR 桥的输出不是 JSON",
                       {"head": text[:200]}) from exc
    if not isinstance(payload, dict):
        raise AppError(503, "OCR_BRIDGE_INVALID_OUTPUT", "OCR 桥的输出不是对象")
    return payload


def to_source_blocks(result: dict[str, Any], *, page: int | None = None,
                     prefix: str = "ocr") -> list[dict[str, Any]]:
    """把 OCR 块映射成平台自己的块形状（与电子版同形，供 ② 与 ③ 直接消费）。

    **一律 `needs_review=True`**：OCR 会看错字与符号，不能默认可信；`latex` 放在 payload 里，
    与电子版公式走同一个字段（T1.3 的单一真源）。未知类型降级成 paragraph 并保留原类型标注，
    绝不丢内容。
    """
    blocks: list[dict[str, Any]] = []
    for index, item in enumerate(result.get("blocks") or []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "paragraph").strip().lower()
        known = kind in BLOCK_TYPES
        text = str(item.get("text") or "")
        anchor = f"ocr:p{page if page is not None else '?'}:b{index + 1}"
        payload: dict[str, Any] = {"ocr": True, "ocr_model": result.get("model"),
                                   "ocr_source": result.get("source")}
        if known:
            payload["ocr_type"] = kind
        else:
            payload["ocr_unmapped_type"] = kind
        if item.get("latex"):
            payload["latex"] = str(item["latex"])
        if item.get("level") is not None:
            try:
                payload["outline_level"] = int(item["level"])
            except (TypeError, ValueError):
                pass
        blocks.append({
            "block_id": f"{prefix}_p{page if page is not None else 'x'}_{index + 1}",
            "block_type": kind if known else "paragraph",
            "text": text,
            "source_anchor": anchor,
            "outline_level": payload.get("outline_level"),
            "payload": payload,
            "needs_review": True,
        })
    return blocks


def result_warnings(result: dict[str, Any], *, page: int | None = None) -> list[str]:
    """把 OCR 自身的不确定性翻译成给教师看的提示（T1.4 的口径）。"""
    warnings = [f"第 {page} 页" if page is not None else "这一页"]
    head = warnings[0]
    notes: list[str] = []
    if result.get("partial"):
        notes.append(f"{head}的识别输出不完整（已抢救出完整的块），表格等内容可能缺失，请逐条核对")
    if not result.get("formulas_with_latex") and any(
            isinstance(block, dict) and block.get("type") == "formula" for block in result.get("blocks") or []):
        notes.append(f"{head}的公式块没有 LaTeX，需要教师补写")
    if result.get("notes"):
        notes.append(f"{head}的识别备注：{str(result['notes'])[:200]}")
    return notes


def describe_blocks(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """给教师端/日志用的摘要：块数、类型分布、公式是否带 LaTeX。"""
    types: dict[str, int] = {}
    for block in blocks:
        key = block.get("block_type") or "unknown"
        types[key] = types.get(key, 0) + 1
    return {"block_count": len(blocks), "types": types,
            "formulas_with_latex": sum(1 for block in blocks
                                       if block.get("block_type") == "formula" and (block.get("payload") or {}).get("latex"))}
