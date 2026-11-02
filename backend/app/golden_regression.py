# -*- coding: utf-8 -*-
"""Golden set 回归：技能升版前，用固定参考课件检查"规则/目录"没被改坏。

比较的是**确定性指标**（结构度量、交互覆盖、模式数），不调用模型、不花钱：
* 覆盖节数不能下降；
* 每章交互模式数不能下降；
* 章节文件数量不能减少。

基线文件：`artifacts/golden/baseline.json`（首次运行自动生成）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "artifacts" / "golden"


def _chapters(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.json")) if directory.is_dir() else []


def evaluate(directory: Path | None = None) -> dict[str, Any]:
    from .courseware_metrics import structure_metrics
    from .interaction_planner import plan_sections

    base = directory or GOLDEN_DIR
    chapters = [path for path in _chapters(base) if path.name not in {"baseline.json", "summary.json"}]
    if not chapters:
        return {"available": False, "reason": "没有 golden set，跳过回归"}
    rows = []
    covered = total = patterns = 0
    for path in chapters:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        blocks = data.get("blocks") or []
        metrics = structure_metrics({"blocks": blocks})
        sections, current = [], None
        for block in blocks:
            if block.get("block_type") == "heading":
                current = {"section_id": block.get("block_id"), "title": "", "blocks": []}
                sections.append(current)
            elif current is not None:
                current["blocks"].append(block)
        plan = plan_sections(sections)
        covered += plan["covered_sections"]
        total += plan["total_sections"]
        patterns += plan["distinct_patterns"]
        rows.append({"file": path.name, "sections": metrics["sections"],
                     "covered": plan["covered_sections"], "patterns": plan["distinct_patterns"]})
    return {"available": True, "chapters": len(rows), "covered": covered,
            "total": total, "patterns": patterns, "rows": rows}


def compare(current: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    regressions = []
    if not current.get("available") or not baseline.get("available"):
        return regressions
    if current["chapters"] < baseline["chapters"]:
        regressions.append(f"golden set 章节数从 {baseline['chapters']} 降到 {current['chapters']}")
    if current["covered"] < baseline["covered"]:
        regressions.append(f"交互覆盖节数从 {baseline['covered']} 降到 {current['covered']}")
    if current["patterns"] < baseline["patterns"]:
        regressions.append(f"交互模式总数从 {baseline['patterns']} 降到 {current['patterns']}")
    return regressions


def run(directory: Path | None = None, *, write_baseline: bool = False) -> dict[str, Any]:
    base = directory or GOLDEN_DIR
    current = evaluate(base)
    path = base / "baseline.json"
    baseline = None
    if path.is_file():
        try:
            baseline = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            baseline = None
    if write_baseline or baseline is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"current": current, "baseline": None, "regressions": [], "baseline_written": True}
    regressions = compare(current, baseline)
    return {"current": current, "baseline": baseline, "regressions": regressions, "baseline_written": False}
