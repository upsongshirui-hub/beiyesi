"""页面 OCR 通道（T1.1）：平台 → DSH → MCP 工具 → 百炼 VL。

测试**不联网、不花模型钱**：桥的调用被替换成预制输出，验证的是平台侧的映射与
**错误处理**——这正是最容易被写成"静默成功"的地方。
"""
import json
from pathlib import Path

import pytest

from app.core import AppError
from app.ocr import (BRIDGE, describe_blocks, ocr_status, result_warnings, run_ocr,
                     to_source_blocks)

GOOD_RESULT = {
    "model": "qwen-vl-ocr-latest", "source": "page.png", "partial": False,
    "notes": None, "formulas_with_latex": 1,
    "blocks": [
        {"type": "heading", "text": "第 6 章 时间序列预测", "level": 1},
        {"type": "paragraph", "text": "移动平均法用最近若干期观测值。"},
        {"type": "formula", "text": r"\hat{y}(t+1) = (1/k)\sum y(i)",
         "latex": r"\hat{y}(t+1) = (1/k)\sum y(i)"},
        {"type": "table", "text": "期数 t | 观测值 y(t)\n1 | 102"},
        {"type": "figure", "text": "（模型自造的类型，应降级但不丢内容）"},
    ],
}


class _Completed:
    def __init__(self, stdout):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = 0


def fake_bridge(monkeypatch, stdout: str):
    # 这些用例验证的是**经 DSH 的桥**那条路（monkeypatch 的是 subprocess.run）；
    # 默认传输已改成"平台直连 MCP 工具"，所以显式切回桥。
    monkeypatch.setenv("JINKE_TOOL_TRANSPORT", "dsh")

    def runner(server, tool, arguments, **kwargs):
        from app.ocr import _parse_bridge_output
        payload = _parse_bridge_output(stdout)
        if payload.get('error'):
            raise AppError(503, 'OCR_FAILED', '识别失败', {'reason': payload['error']})
        assert tool == 'parse_page'
        return payload.get('result', {})
    monkeypatch.setattr("app.dsh_runtime.call_tool", runner)


def test_status_is_honest_about_images_and_pdf(tmp_path):
    status = ocr_status()
    assert status["bridge"].endswith("tools/mcp/ocr_bridge.mjs")
    assert ".png" in status["accepts"]
    assert status["rejects"] == [".pdf"], "PDF 不支持这件事必须写在状态里"


def test_a_pdf_is_refused_before_any_model_call(tmp_path, monkeypatch):
    """实测：百炼把 PDF 当图片会 400。与其跑到模型那里失败，不如在这里说清。"""
    called = []
    monkeypatch.setattr("app.ocr.subprocess.run", lambda *a, **k: called.append(1))
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(AppError) as failure:
        run_ocr(pdf)
    assert failure.value.code == "OCR_NEEDS_RASTERIZATION"
    assert failure.value.status == 422
    assert "按页转成图片" in failure.value.message
    assert "不接受 PDF" in failure.value.message
    assert not called, "拒绝要在调用桥之前发生"


def test_a_missing_file_is_reported(tmp_path):
    with pytest.raises(AppError) as failure:
        run_ocr(tmp_path / "nope.png")
    assert failure.value.code == "OCR_FILE_MISSING"


def test_a_good_result_passes_through(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    fake_bridge(monkeypatch, json.dumps({"file": str(image), "model": "m", "result": GOOD_RESULT}))
    result = run_ocr(image)
    assert result["blocks"][0]["text"] == "第 6 章 时间序列预测"


def test_bridge_errors_and_garbage_are_not_silent_success(tmp_path, monkeypatch):
    image = tmp_path / "page.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")

    fake_bridge(monkeypatch, json.dumps({"error": "百炼返回 400：bad image"}))
    with pytest.raises(AppError) as failure:
        run_ocr(image)
    assert failure.value.code == "OCR_FAILED"
    assert "400" in failure.value.details["reason"]

    fake_bridge(monkeypatch, "这不是 JSON")
    with pytest.raises(AppError) as failure:
        run_ocr(image)
    assert failure.value.code == "OCR_BRIDGE_INVALID_OUTPUT"

    fake_bridge(monkeypatch, "")
    with pytest.raises(AppError) as failure:
        run_ocr(image)
    assert failure.value.code == "OCR_BRIDGE_NO_OUTPUT"

    # "成功但零块"必须当失败——否则教师会以为这一页识别过了
    fake_bridge(monkeypatch, json.dumps({"result": {"model": "m", "blocks": []}}))
    with pytest.raises(AppError) as failure:
        run_ocr(image)
    assert failure.value.code == "OCR_EMPTY_RESULT"


def test_blocks_are_mapped_into_the_platform_shape_and_never_auto_trusted():
    blocks = to_source_blocks(GOOD_RESULT, page=3)
    assert [block["block_type"] for block in blocks] == ["heading", "paragraph", "formula", "table", "paragraph"]
    assert all(block["needs_review"] is True for block in blocks), "OCR 结果一律待复核"
    formula = blocks[2]
    assert formula["payload"]["latex"] == GOOD_RESULT["blocks"][2]["latex"], "LaTeX 与电子版同一个字段"
    assert formula["payload"]["ocr"] is True and formula["payload"]["ocr_model"] == "qwen-vl-ocr-latest"
    heading = blocks[0]
    assert heading["outline_level"] == 1 and heading["source_anchor"] == "ocr:p3:b1"
    # 模型自造的类型：降级成 paragraph，但原类型与文本都不丢
    unmapped = blocks[4]
    assert unmapped["payload"]["ocr_unmapped_type"] == "figure"
    assert unmapped["text"].startswith("（模型自造")
    summary = describe_blocks(blocks)
    assert summary == {"block_count": 5, "types": {"heading": 1, "paragraph": 2, "formula": 1, "table": 1},
                       "formulas_with_latex": 1}


def test_partial_and_missing_latex_become_teacher_facing_warnings():
    partial = {**GOOD_RESULT, "partial": True}
    warnings = result_warnings(partial, page=7)
    assert any("第 7 页" in item and "不完整" in item for item in warnings), "partial 必须说出来"

    no_latex = {**GOOD_RESULT, "formulas_with_latex": 0}
    warnings = result_warnings(no_latex, page=7)
    assert any("没有 LaTeX" in item for item in warnings)

    clean = result_warnings(GOOD_RESULT, page=7)
    assert clean == [], "正常的页不该刷屏"
