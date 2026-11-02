"""对真实教材做一次只读体检（T1.x 素材验证）。

输出写到 UTF-8 文件，避免 PowerShell 把中文按 GBK 解码成乱码。
用法：python tools/inspect_real_material.py <docx路径> <输出文件>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.source_parser import parse_docx  # noqa: E402


def main() -> int:
    source_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    src = parse_docx(source_path.read_bytes(), source_path.name)

    lines: list[str] = []
    add = lines.append

    kinds: dict[str, int] = {}
    for block in src.blocks:
        kinds[block.block_type] = kinds.get(block.block_type, 0) + 1

    add(f"文件：{source_path.name}  {source_path.stat().st_size} 字节")
    add(f"块数：{len(src.blocks)}    类型分布：{json.dumps(kinds, ensure_ascii=False)}")
    add(f"警告：{len(src.warnings)}")
    for warning in src.warnings:
        add(f"  - {warning}")
    add(f"summary：{json.dumps(src.summary or {}, ensure_ascii=False)[:600]}")

    add("")
    add("== 标题（前 30 个）==")
    headings = [block for block in src.blocks if block.block_type == "heading"]
    for block in headings[:30]:
        level = (block.payload or {}).get("outline_level")
        add(f"  [L{level}] {str(block.text)[:80]}")

    add("")
    add("== 公式 ==")
    math_items = [(block, item) for block in src.blocks
                  for item in ((block.payload or {}).get("native_math") or []) if isinstance(item, dict)]
    add(f"公式总数：{len(math_items)}    带 LaTeX：{sum(1 for _, item in math_items if item.get('latex'))}")
    for index, (_, item) in enumerate(math_items):
        latex = item.get("latex")
        mark = "✅" if latex else "❌"
        add(f"  {mark} #{index + 1} latex={str(latex)[:90]}")
        if not latex:
            add(f"       keys={sorted(item)}")
            add(f"       text={str(item.get('text') or item.get('linear') or '')[:120]}")
            structure = item.get("structure")
            if structure is not None:
                add(f"       structure(前 600)：{str(structure)[:600]}")

    add("")
    add("== 块示例（前 25 个）==")
    for block in src.blocks[:25]:
        content = str(block.text)
        add(f"  [{block.block_type}] {content[:90]}")

    add("")
    add("== 目录树 ==")

    def walk(nodes, depth=0):
        for node in nodes:
            title = getattr(node, "title", None) or (node.get("title") if isinstance(node, dict) else "")
            add(f"  {'  ' * depth}- {str(title)[:70]}")
            children = getattr(node, "children", None)
            if children is None and isinstance(node, dict):
                children = node.get("children")
            if children and depth < 2:
                walk(children, depth + 1)

    walk(src.directory or [])

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"报告已写入：{out_path}  行数={len(lines)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
