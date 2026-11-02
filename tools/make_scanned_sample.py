"""用**真实教材**造一份"扫描件"样本（T1.1 质量对照用）。

为什么这样做，而不是找一份真扫描件：

* 本机没有 LibreOffice，`docx → PDF` 走不通；
* 但更重要的是**对照的需要**：要判断 OCR 的质量，最有力的比法是**同一份内容的两条路**——
  电子解析（已经可用 ✅）与"把它印成图再识别" ✅。同一段文字、同一个表格、同一个公式，
  差别只来自"有没有文字层"，差异就能归因到 OCR 本身。

⚠️ **必须说清的局限**：这是**干净栅格**（我们自己排版的图），不是真实扫描件——没有纸张噪点、
没有歪斜、没有复印灰度。所以它能回答"**OCR 能不能正确认出这段真实教材内容**"，
**不能**回答"真实扫描件上效果如何"。后者仍需要一份真扫描样张。

用法：
    .venv\\Scripts\\python.exe tools\\make_scanned_sample.py <docx> [输出目录]
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.source_parser import parse_docx  # noqa: E402

PAGE_WIDTH, PAGE_HEIGHT = 595, 842          # A4 @72dpi（给 PyMuPDF 用点为单位）
MARGIN = 56
LINE_HEIGHT = 20
FONT_SIZE = 11


def take_section(source, prefix: str) -> list:
    """取某个小节（例如 6.0）下的块：从该小节标题起，到下一个同级标题为止。"""
    blocks = list(source.blocks)
    start = None
    for index, block in enumerate(blocks):
        text = str(block.text or "")
        if block.block_type == "heading" and text.strip().startswith(prefix):
            start = index
            break
    if start is None:
        return blocks[:40]
    picked = []
    for block in blocks[start:]:
        text = str(block.text or "")
        if picked and block.block_type == "heading" and text.strip()[:3].count(".") and not text.strip().startswith(prefix):
            break
        picked.append(block)
        if len(picked) >= 60:
            break
    return picked


def render(blocks, target_png: Path, target_pdf: Path) -> dict:
    """把块画成一张页图，再做成**只含图片、没有文字层**的 PDF（即"扫描件"）。"""
    import fitz

    document = fitz.open()
    page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    y = MARGIN
    drawn = {"headings": 0, "paragraphs": 0, "formulas": 0, "tables": 0, "lines": 0}

    def write_line(text: str, size: int = FONT_SIZE, indent: int = 0) -> None:
        nonlocal y
        if y > PAGE_HEIGHT - MARGIN:
            return
        page.insert_text((MARGIN + indent, y), text[:64], fontname="china-s", fontsize=size)
        y += LINE_HEIGHT
        drawn["lines"] += 1

    for block in blocks:
        text = " ".join(str(block.text or "").split())
        if not text:
            continue
        if block.block_type == "heading":
            write_line(text, size=13 if text.startswith(("第", "6.0")) else 12)
            drawn["headings"] += 1
        elif block.block_type == "formula":
            # 真实教材页面印的是**排版后的式子**，不是 LaTeX 源码。这里没有 TeX 引擎，
            # 退而求其次用它的**线性文本**（课程里"线性文本"就是为此保留的），
            # 至少不要印出 `[formula] \left(` 这种只存在于我们自己中间格式里的东西。
            rendered = ""
            for entry in (block.payload or {}).get("native_math") or []:
                if isinstance(entry, dict):
                    rendered = str(entry.get("linear_text_not_rendering") or entry.get("latex") or "")
                    if rendered:
                        break
            write_line(rendered[:60] or text[:60], size=10, indent=12)
            drawn["formulas"] += 1
        elif block.block_type == "table":
            for row in text.split("\n")[:6]:
                write_line(row[:64], size=10, indent=12)
            drawn["tables"] += 1
        else:
            # 按行宽硬折行，尽量像正文排版
            chunk = 44
            for index in range(0, min(len(text), chunk * 6), chunk):
                write_line(text[index:index + chunk], indent=10)
            drawn["paragraphs"] += 1

    pixmap = page.get_pixmap(dpi=150)
    pixmap.save(target_png)

    # 再做一个**只含这张图**的 PDF：没有文字层，正是"扫描页"的形态
    scanned = fitz.open()
    scanned_page = scanned.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    scanned_page.insert_image(fitz.Rect(0, 0, PAGE_WIDTH, PAGE_HEIGHT), filename=str(target_png))
    scanned.save(target_pdf)
    scanned.close()
    document.close()
    return drawn


def main() -> int:
    docx_path = Path(sys.argv[1])
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "artifacts" / "scanned-sample"
    out_dir.mkdir(parents=True, exist_ok=True)
    source = parse_docx(docx_path.read_bytes(), docx_path.name)
    blocks = take_section(source, "6.0")
    png = out_dir / "6.0-page.png"
    pdf = out_dir / "6.0-scanned.pdf"
    drawn = render(blocks, png, pdf)
    print(f"SAMPLE blocks={len(blocks)} drawn={drawn}")
    print(f"SAMPLE png={png} ({png.stat().st_size} bytes)")
    print(f"SAMPLE pdf={pdf} ({pdf.stat().st_size} bytes)  注意：只含图片，无文字层")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
