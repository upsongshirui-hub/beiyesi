"""定位公式 LaTeX 里"命令后缺分隔"的真实成因（只读探测）。

输出 UTF-8 报告到 artifacts/，避免 PowerShell 的编码干扰。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.omml_latex import SYMBOLS, _escape, omml_to_latex  # noqa: E402
from app.source_parser import parse_docx  # noqa: E402
from lxml import etree  # noqa: E402


def main() -> int:
    source_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    src = parse_docx(source_path.read_bytes(), source_path.name)

    lines: list[str] = []
    add = lines.append

    add("== 隔离测试：_escape 对 × 与 · 的处理 ==")
    add(f"  repr(SYMBOLS['×']) = {SYMBOLS.get('×')!r}")
    add(f"  repr(SYMBOLS['⋅']) = {SYMBOLS.get('⋅')!r}")
    add(f"  repr(_escape('T×S'))  = {_escape('T×S')!r}")
    add(f"  repr(_escape('a·max')) = {_escape('a·max')!r}")
    add(f"  repr(_escape('w·y'))   = {_escape('w·y')!r}")
    add(f"  是否有 ϕ(U+03D5) 映射: {'ϕ' in SYMBOLS}   是否有 ℓ(U+2113) 映射: {'ℓ' in SYMBOLS}")

    add("")
    add("== 真实文档里含 \\times / \\cdot 的公式（repr，空格可见）==")
    found = 0
    for block in src.blocks:
        for item in ((block.payload or {}).get("native_math") or []):
            if not isinstance(item, dict):
                continue
            latex = str(item.get("latex") or "")
            if ("\\times" in latex or "\\cdot" in latex) and found < 6:
                found += 1
                add(f"  --- 第 {found} 例 ---")
                add(f"  repr(latex) = {latex!r}")
                add(f"  linear      = {str(item.get('linear_text_not_rendering') or '')[:120]!r}")

    add("")
    add("== 直接在 OMML 上复算，看是不是转换器本身的问题 ==")
    import zipfile
    with zipfile.ZipFile(source_path) as archive:
        xml = archive.read("word/document.xml")
    root = etree.fromstring(xml)
    ns = {"m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
          "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    shown = 0
    for formula in root.findall(".//m:oMath", ns):
        latex, supported = omml_to_latex(formula)
        if "\\times" in latex and shown < 3:
            shown += 1
            add(f"  --- OMML 复算 {shown} ---")
            add(f"  repr(omml_to_latex) = {latex!r}   supported={supported}")
            text = "".join(element.text or "" for element in formula.iter()
                           if isinstance(element.tag, str) and element.tag.endswith("}t"))
            add(f"  repr(全部 m:t 文本) = {text[:160]!r}")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"written={out_path} lines={len(lines)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
