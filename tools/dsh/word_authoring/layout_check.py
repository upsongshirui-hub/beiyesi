"""Objective Word layout measurements after a real render (read-only).

Reports content that leaves the text area: rendered page ink beyond the left/right
margins, and DOCX tables/drawings declared wider than their section's text width.
This is evidence for the author/reviewer, not an approval or a pass/fail verdict.

Usage: layout_check.py <workspace> <lesson.docx> <document.pdf> <pages.json>
pages.json is a JSON list of absolute page image paths in page order.
"""
import json
import sys
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(sys.argv[1]) / "output" / ".python-packages"))
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
INK_LEVEL = 230        # grayscale below this counts as ink (borders, text, fills)
PAGE_TOLERANCE_PT = 8  # Word/LibreOffice shift table borders ~5.4-5.8pt into the margin by default
TABLE_TOLERANCE_PT = 1


def twips(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def section_geometry(sect):
    size, margin = sect.find(W + "pgSz"), sect.find(W + "pgMar")
    width = twips(size.get(W + "w"), 11906) if size is not None else 11906
    height = twips(size.get(W + "h"), 16838) if size is not None else 16838
    left = twips(margin.get(W + "left"), 1800) if margin is not None else 1800
    right = twips(margin.get(W + "right"), 1800) if margin is not None else 1800
    gutter = twips(margin.get(W + "gutter"), 0) if margin is not None else 0
    return {"page_width_pt": width / 20, "page_height_pt": height / 20, "left_pt": (left + gutter) / 20,
            "right_pt": right / 20, "text_width_pt": (width - left - right - gutter) / 20}


def near_text(elements, index):
    for element in reversed(elements[max(0, index - 3):index]):
        text = "".join(node.text or "" for node in element.iter(W + "t")).strip()
        if text:
            return text[:60]
    return ""


def docx_findings(path):
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(W + "body")
    children = list(body)
    # Paragraph-level sectPr closes a section; the body-level sectPr is the last one.
    sections, owner = [], []
    for element in children:
        sect = element.find(W + "pPr/" + W + "sectPr") if element.tag == W + "p" else None
        owner.append(len(sections))
        if sect is not None:
            sections.append(section_geometry(sect))
    final = body.find(W + "sectPr")
    sections.append(section_geometry(final) if final is not None else section_geometry(ET.Element("x")))
    findings, table_number = [], 0
    for index, element in enumerate(children):
        geometry = sections[min(owner[index], len(sections) - 1)]
        limit = geometry["text_width_pt"]
        if element.tag == W + "tbl":
            table_number += 1
            props = element.find(W + "tblPr")
            declared = props.find(W + "tblW") if props is not None else None
            indent = props.find(W + "tblInd") if props is not None else None
            grid = sum(twips(col.get(W + "w")) for col in element.findall(W + "tblGrid/" + W + "gridCol")) / 20
            # Microsoft Word widens an auto-width table to its cell widths even when
            # LibreOffice keeps the grid, so the widest row of tcW values matters too.
            rows = []
            for row in element.findall(W + "tr"):
                cells = [cell.find(W + "tcPr/" + W + "tcW") for cell in row.findall(W + "tc")]
                rows.append(sum(twips(cell.get(W + "w")) for cell in cells
                                if cell is not None and cell.get(W + "type") in (None, "dxa")) / 20)
            width = max([grid] + rows)
            if declared is not None and declared.get(W + "type") == "dxa":
                width = max(width, twips(declared.get(W + "w")) / 20)
            elif declared is not None and declared.get(W + "type") == "pct":
                raw = str(declared.get(W + "w") or "0")
                pct = float(raw[:-1]) if raw.endswith("%") else twips(raw) / 50
                width = max(width, limit * pct / 100)
            offset = twips(indent.get(W + "w")) / 20 if indent is not None and indent.get(W + "type") in (None, "dxa") else 0
            if width + offset > limit + TABLE_TOLERANCE_PT:
                findings.append({"kind": "table_wider_than_text", "table": table_number, "width_pt": round(width + offset, 1),
                                 "text_width_pt": round(limit, 1), "near": near_text(children, index)})
        for extent in element.iter(WP + "extent"):
            width = twips(extent.get("cx")) / 12700  # EMU -> pt
            if width > limit + TABLE_TOLERANCE_PT:
                findings.append({"kind": "drawing_wider_than_text", "width_pt": round(width, 1),
                                 "text_width_pt": round(limit, 1), "near": near_text(children, index + 1)})
    return sections, findings


def page_findings(pdf, images, sections):
    from PIL import Image
    try:
        import pypdfium2
        document = pypdfium2.PdfDocument(str(pdf))
        sizes = [document[i].get_size() for i in range(len(document))]
        document.close()
    except Exception:
        sizes = []
    findings = []
    for number, image_path in enumerate(images, 1):
        with Image.open(image_path) as source:
            gray = source.convert("L")
        width_px, height_px = gray.size
        page_w = sizes[number - 1][0] if number - 1 < len(sizes) else None
        candidates = [s for s in sections if page_w is None or abs(s["page_width_pt"] - page_w) <= 2] or sections
        # Several sections can share a page size; judge against the most lenient margins.
        geometry = max(candidates, key=lambda s: s["page_width_pt"] - s["right_pt"] - s["left_pt"])
        page_w = page_w or geometry["page_width_pt"]
        scale = width_px / page_w
        ink = gray.point(lambda value: 255 if value < INK_LEVEL else 0)
        box = ink.getbbox()
        if not box:
            continue
        left_px, right_px = box[0], box[2]
        full_bleed = left_px <= 5 * scale and right_px >= width_px - 5 * scale
        text_left = geometry["left_pt"] * scale
        text_right = (page_w - geometry["right_pt"]) * scale
        for side, start, stop, overflow in (
                ("right", int(text_right + PAGE_TOLERANCE_PT * scale), width_px, (right_px - text_right) / scale),
                ("left", 0, int(text_left - PAGE_TOLERANCE_PT * scale), (text_left - left_px) / scale)):
            if stop - start <= 0 or overflow <= PAGE_TOLERANCE_PT:
                continue
            strip = ink.crop((start, 0, stop, height_px))
            pixels = strip.histogram()[255]
            if pixels < 3:
                continue
            findings.append({"kind": "page_ink_outside_text_area", "page": number, "side": side,
                             "overflow_pt": round(overflow, 1), "ink_pixels": pixels,
                             "text_edge_pt": round((text_right if side == "right" else text_left) / scale, 1),
                             **({"full_bleed_design": True} if full_bleed else {})})
    return findings


def main():
    _, workspace, docx, pdf, pages = sys.argv
    images = json.loads(Path(pages).read_text(encoding="utf-8"))
    sections, findings = docx_findings(docx)
    page_error = None
    try:
        findings = page_findings(pdf, images, sections) + findings
    except Exception as error:  # e.g. PyMuPDF renderer without Pillow
        page_error = f"{type(error).__name__}: {error}"[:300]
    print(json.dumps({"checked": True, "pages_checked": 0 if page_error else len(images),
                      **({"page_check_error": page_error} if page_error else {}),
                      "method": "页面图墨迹相对Word版心左右边界（容差8pt，覆盖表格默认单元格边距）＋DOCX表格/图片声明宽度对比版心宽度",
                      "text_area": [{k: round(v, 1) for k, v in s.items()} for s in sections[:6]],
                      "findings": findings[:60], "findings_total": len(findings),
                      "note": "客观几何测量，仅作排版旁证；页面越界多为表格列宽、长串不可断行或图片过宽，"
                              "需修改后重新render_docx。full_bleed_design表示该页墨迹贴近纸张两侧，可能是有意的满版装饰，请查看后判断。"},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
