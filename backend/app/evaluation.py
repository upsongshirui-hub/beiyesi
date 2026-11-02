"""评测集与回放（§7 P1 / T7.3）。

三件核心能力各取一组**确定性**指标，**离线回放、不调模型**：

| 能力 | 入口 |
|---|---|
| QMD 转换 | `qmd.build_qmd(source, confirmation)` |
| 资源生成 | `lesson_pipeline._local_blueprint(qmd)`（本地确定性蓝图） |
| 讲解 | `narration.section_entries_of` + `estimate_narration_plan` |

**验收口径来自 §7 P1**："同一输入可回放出一致结果，或**可解释的差异**（模型版本 /
工具版本 / 随机性）"。所以对比**不判好坏**——那需要 §10 里仍然缺的"好课件 5 条标准"；
它如实报出差异，并**解释差异来自哪里**：语料换了 / 能力版本升了 / 代码行为漂移了。

语料固定在 `backend/evaluation/`（提交进仓库，`tools/make_evaluation_corpus.py` 说明怎么造的）。
基线报告固定在 `docs/contracts/evaluation-baseline.json`；更新基线要用
`tools/replay_evaluation.py --update`，不能手改数字。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
CORPUS_DIR = REPO_ROOT / "backend" / "evaluation"
BASELINE_PATH = REPO_ROOT / "docs" / "contracts" / "evaluation-baseline.json"

# 语料与它对应的能力：docx 覆盖 QMD 转换 + 资源生成 + 讲解；扫描 PDF 覆盖"部分成功"。
FIXTURES = ("textbook-chapter.docx", "mixed-scan.pdf")


def corpus_digest() -> str:
    """语料内容指纹——语料一改，报告里的差异就有了明确解释。"""
    digest = hashlib.sha256()
    for name in FIXTURES:
        path = CORPUS_DIR / name
        digest.update(name.encode("utf-8"))
        digest.update(path.read_bytes() if path.is_file() else b"<missing>")
    return digest.hexdigest()


def corpus_status() -> dict[str, Any]:
    return {name: {"present": (CORPUS_DIR / name).is_file(),
                   "bytes": (CORPUS_DIR / name).stat().st_size if (CORPUS_DIR / name).is_file() else 0}
            for name in FIXTURES}


def _counts(blocks: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for block in blocks:
        key = str(block.get("block_type") or "unknown")
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def _qmd_metrics(source, confirmation) -> tuple[dict[str, Any], Any]:
    from .qmd import _flatten, build_qmd
    qmd = build_qmd(source, confirmation)
    blocks = [block.model_dump(mode="json") for block in qmd.blocks]
    # content 有的是字符串（正文块），有的是 dict（带 native_math 的结构块）——别假设形状。
    math_entries = [item for block in blocks
                    if isinstance(block.get("content"), dict)
                    for item in (block["content"].get("native_math") or [])
                    if isinstance(item, dict)]
    metrics = {
        "blocks": len(blocks),
        "by_type": _counts(blocks),
        "headings": sum(1 for block in blocks if block.get("block_type") == "heading"),
        "formulas": sum(1 for block in blocks if block.get("block_type") == "formula"),
        "formulas_with_latex": sum(1 for item in math_entries if item.get("latex")),
        "tables": sum(1 for block in blocks if block.get("block_type") == "table"),
        # 目录树在 source 上（QmdDocument 没有 directory 字段）。
        "directory_nodes": len(_flatten(source.directory)),
        "characters": sum(len(json.dumps(block.get("content"), ensure_ascii=False))
                          if not isinstance(block.get("content"), str) else len(block["content"])
                          for block in blocks),
    }
    return metrics, qmd


def _blueprint_metrics(qmd) -> dict[str, Any]:
    from .lesson_pipeline import _local_blueprint
    blueprint = _local_blueprint(qmd)
    items = blueprint.get("items") or []
    kinds: dict[str, int] = {}
    for item in items:
        key = str(item.get("template_id") or item.get("kind") or "unknown")
        kinds[key] = kinds.get(key, 0) + 1
    return {"items": len(items), "by_template": dict(sorted(kinds.items())),
            "capability_gaps": len(blueprint.get("capability_gaps") or [])}


def _narration_metrics(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    from .narration import estimate_narration_plan, section_entries_of
    entries = section_entries_of(blocks)
    selected = [entry["section_block_id"] for entry in entries]
    plan = estimate_narration_plan(entries, selected, speech_rate=1.0, chars_per_second=4.5, price=None)
    return {"sections": len(entries),
            "characters": sum(int(entry.get("characters") or 0) for entry in entries),
            # 键名必须与计划一致：先前写成 total_seconds，于是**静默**记成 0.0
            # （是基线文件把 plan_keys 一起记下来才让它露出来的）。
            "estimated_seconds": round(float(plan.get("estimated_seconds") or 0.0), 3),
            "total_characters": int(plan.get("total_characters") or 0),
            "plan_keys": sorted(plan.keys())}


def replay() -> dict[str, Any]:
    """跑一遍离线回放。**不调模型、不写文件。**"""
    from .qmd import DirectoryConfirmation, _flatten, _outline_items
    from .source_parser import parse_docx, parse_pdf
    from .capabilities import capability_versions

    report: dict[str, Any] = {"corpus_digest": corpus_digest(),
                              "capabilities": capability_versions(), "fixtures": {}}

    docx_path = CORPUS_DIR / "textbook-chapter.docx"
    if docx_path.is_file():
        source = parse_docx(docx_path.read_bytes(), docx_path.name)
        outline = _outline_items(source)
        confirmation = DirectoryConfirmation(selected_node_ids=[item["id"] for item in outline],
                                             include_full_text=True, course_title="评测语料",
                                             chapter_title="第 6 章", audience="本科生 · 入门")
        qmd_metrics, qmd = _qmd_metrics(source, confirmation)
        blocks = [block.model_dump(mode="json") for block in qmd.blocks]
        entry = {"source": {"blocks": len(source.blocks), "directory_nodes": len(_flatten(source.directory)),
                            "formulas_with_latex": sum(
                                1 for block in source.blocks
                                for item in (block.payload.get("native_math") or [])
                                if isinstance(item, dict) and item.get("latex")),
                            "warnings": len(source.warnings)},
                 "qmd": qmd_metrics,
                 "resources": _blueprint_metrics(qmd),
                 "narration": _narration_metrics(blocks)}
        report["fixtures"][docx_path.name] = entry

    pdf_path = CORPUS_DIR / "mixed-scan.pdf"
    if pdf_path.is_file():
        pdf = parse_pdf(pdf_path.read_bytes(), pdf_path.name)
        report["fixtures"][pdf_path.name] = {
            "pages": (pdf.summary or {}).get("pages"),
            "blocks": len(pdf.blocks),
            "ocr_required_pages": (pdf.summary or {}).get("ocr_required_pages") or [],
            "warnings": len(pdf.warnings),
        }
    return report


def compare(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """逐叶子比较，并**解释**差异来源。不判好坏——判好坏需要人定的评分标准。"""
    differences: list[dict[str, Any]] = []

    def walk(prefix: str, left: Any, right: Any) -> None:
        if isinstance(left, dict) and isinstance(right, dict):
            for key in sorted(set(left) | set(right)):
                walk(f"{prefix}.{key}" if prefix else key, left.get(key), right.get(key))
            return
        if left != right:
            differences.append({"path": prefix, "baseline": left, "current": right})

    walk("", baseline, current)

    explanations: list[str] = []
    if baseline.get("corpus_digest") != current.get("corpus_digest"):
        explanations.append("语料本身变了（corpus_digest 不同）——这是**预期内的更新**，需要重新审定基线")
    changed_capabilities = {key: {"baseline": baseline.get("capabilities", {}).get(key),
                                  "current": current.get("capabilities", {}).get(key)}
                            for key in set(baseline.get("capabilities", {})) | set(current.get("capabilities", {}))
                            if baseline.get("capabilities", {}).get(key) != current.get("capabilities", {}).get(key)}
    if changed_capabilities:
        explanations.append(f"能力版本变了：{sorted(changed_capabilities)}——产物变化**可解释**，属预期")
    if differences and not explanations:
        explanations.append("语料与能力版本都没变 → 这是**代码行为漂移**，应查清原因后再决定是否更新基线")

    return {"identical": not differences, "differences": differences,
            "changed_capabilities": changed_capabilities, "explanations": explanations}


def load_baseline() -> dict[str, Any] | None:
    if not BASELINE_PATH.is_file():
        return None
    try:
        return json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    except ValueError:
        return None


def replay_status() -> dict[str, Any]:
    """只读状态：语料是否就位、基线是否存在。供状态接口使用。"""
    return {"corpus": corpus_status(), "baseline": str(BASELINE_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
            "baseline_present": BASELINE_PATH.is_file(),
            "note": "回放不调模型；对比只报差异并解释来源，不判好坏（缺少人定的 5 条评分标准）"}
