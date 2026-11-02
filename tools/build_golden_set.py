# -*- coding: utf-8 -*-
"""把参考课件的 Quarto QMD 转成平台 QMD JSON，作为 golden set 与结构/交互分析输入。

用法：python tools/build_golden_set.py [--source artifacts/refs/ch4-text] [--out artifacts/golden]
产出：每个 QMD 一个 JSON（block_type ∈ heading/paragraph/figure/table/formula/code），
以及 summary.json（结构度量 + 交互配方建议），供后续回归对比。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.courseware_metrics import structure_metrics  # noqa: E402
from app.interaction_planner import plan_sections, profile_blocks  # noqa: E402

IMAGE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
HEADING = re.compile(r"^(#{1,6})\s+(.+)$")


def _clean(text: str) -> str:
    text = re.sub(r"[*_`]{1,2}([^*_`]+)[*_`]{1,2}", r"\1", text)
    text = re.sub(r"\{#[^}]+\}", "", text)
    return text.strip()


def parse_qmd(text: str, source: str) -> list[dict]:
    blocks: list[dict] = []
    lines = text.splitlines()
    index = 0
    counter = 0

    def add(kind: str, content: dict) -> None:
        nonlocal counter
        counter += 1
        blocks.append({"block_id": f"g_{counter:04d}", "block_type": kind, "content": content,
                       "source_anchor": [f"{source}#{counter}"]})

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        if stripped.startswith("```"):
            fence = stripped[:3]
            body = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                body.append(lines[index])
                index += 1
            index += 1
            add("code", {"text": "\n".join(body)[:8000]})
            continue
        if stripped.startswith("$$"):
            body = [stripped.strip("$")]
            if stripped.count("$$") == 1:
                index += 1
                while index < len(lines) and "$$" not in lines[index]:
                    body.append(lines[index])
                    index += 1
                index += 1
            else:
                index += 1
            add("formula", {"text": "\n".join(body)[:2000]})
            continue
        match = HEADING.match(stripped)
        if match:
            add("heading", {"text": _clean(match.group(2))})
            index += 1
            continue
        image = IMAGE.search(stripped)
        if image:
            add("figure", {"text": _clean(stripped), "asset_path": image.group(1)})
            index += 1
            continue
        if stripped.startswith(":::"):
            index += 1
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            rows = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                rows.append(lines[index].strip())
                index += 1
            add("table", {"text": "\n".join(rows)[:4000]})
            continue
        # 普通段落：连续非空行合并，遇到结构标记停止
        body = [stripped]
        index += 1
        while index < len(lines):
            nxt = lines[index].strip()
            if (not nxt or nxt.startswith(("```", "$$", "#", ":::", "|"))) or IMAGE.search(nxt):
                break
            body.append(nxt)
            index += 1
        add("paragraph", {"text": _clean(" ".join(body))[:4000]})
    return blocks


def sections_of(blocks: list[dict]) -> list[dict]:
    sections, current = [], None
    for block in blocks:
        if block["block_type"] == "heading":
            current = {"section_id": block["block_id"], "title": block["content"]["text"][:60], "blocks": []}
            sections.append(current)
        elif current is not None:
            current["blocks"].append(block)
    if not sections and blocks:
        sections.append({"section_id": "chapter", "title": "正文", "blocks": blocks})
    return sections


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default=str(ROOT / "artifacts" / "refs" / "ch4-text"))
    parser.add_argument("--out", default=str(ROOT / "artifacts" / "golden"))
    args = parser.parse_args()
    source = pathlib.Path(args.source)
    out = pathlib.Path(args.out)
    files = sorted(source.rglob("*.qmd"))
    if not files:
        raise SystemExit(f"没有找到 QMD：{source}")
    summary = {"source": str(source), "chapters": []}
    for path in files:
        blocks = parse_qmd(path.read_text(encoding="utf-8", errors="replace"), path.name)
        chapter = {"chapter_title": path.stem, "blocks": blocks}
        target = out / "ch4" / (path.stem + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(chapter, ensure_ascii=False, indent=1), encoding="utf-8")
        metrics = structure_metrics(chapter)
        plan = plan_sections(sections_of(blocks))
        row = {"file": path.name, "sections": metrics["sections"], "paragraphs": metrics["paragraphs"],
               "figures": metrics["figures"], "tables": metrics["tables"],
               "formulas": metrics["formulas"], "code_blocks": metrics["code_blocks"],
               "density_warnings": len(metrics["warnings"]),
               "covered_sections": plan["covered_sections"], "distinct_patterns": plan["distinct_patterns"],
               "modes_used": plan["modes_used"],
               "section_patterns": [[r["pattern"] for r in p["recipes"]] for p in plan["plans"]][:12]}
        summary["chapters"].append(row)
        print(f"{path.name}: 节 {row['sections']} | 段 {row['paragraphs']} | 图 {row['figures']} | "
              f"表 {row['tables']} | 公式 {row['formulas']} | 代码 {row['code_blocks']} | "
              f"告警 {row['density_warnings']} | 交互 {row['distinct_patterns']} 种")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n写入 {out}（含 summary.json）")


if __name__ == "__main__":
    main()
