"""生成评测语料（§7 P1 / T7.3）。

为什么要有这个脚本、又为什么要把产物一起提交：

* 评测集要**固定**——语料随生成脚本变化，基线就不成基线了。所以产物（`backend/evaluation/`）
  是**提交进仓库**的，脚本只负责"怎么造出来的"可复核。
* 语料**不依赖新库**：docx 用 ZIP + OOXML 手写（与测试里的做法一致），PDF 用 pypdf 拼
  "有文字层的一页 + 空白扫描页"。

用法：
    .venv\\Scripts\\python.exe tools\\make_evaluation_corpus.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "backend" / "evaluation"

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"

DOCUMENT = f"""<w:document xmlns:w="{W}" xmlns:m="{M}">
  <w:body>
    <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>第 6 章 时间序列预测</w:t></w:r></w:p>
    <w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>6.2 移动平均法</w:t></w:r></w:p>
    <w:p><w:r><w:t>移动平均法用最近若干期观测值的算术平均作为下一期的预测值。</w:t></w:r></w:p>
    <w:p>
      <w:r><w:t>预测公式：</w:t></w:r>
      <m:oMath>
        <m:f>
          <m:num><m:r><m:t>1</m:t></m:r></m:num>
          <m:den><m:r><m:t>k</m:t></m:r></m:den>
        </m:f>
        <m:r><m:t> </m:t></m:r>
        <m:nary>
          <m:naryPr><m:chr m:val="\u2211"/><m:limLoc m:val="undOvr"/></m:naryPr>
          <m:sub><m:r><m:t>i=t-k+1</m:t></m:r></m:sub>
          <m:sup><m:r><m:t>t</m:t></m:r></m:sup>
          <m:e><m:r><m:t>y(i)</m:t></m:r></m:e>
        </m:nary>
      </m:oMath>
      <w:r><w:t>，其中 k 为窗口长度。</w:t></w:r>
    </w:p>
    <w:p><w:r><w:t>下表给出示例数据：</w:t></w:r></w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>期数 t</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>观测值 y(t)</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>预测值</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>1</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>102</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>—</w:t></w:r></w:p></w:tc></w:tr>
      <w:tr><w:tc><w:p><w:r><w:t>2</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>108</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>102.0</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
    <w:p><w:pPr><w:pStyle w:val="Heading2"/></w:pPr><w:r><w:t>6.3 示例代码</w:t></w:r></w:p>
    <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
      <w:r><w:t>def moving_average(values, window):</w:t></w:r></w:p>
    <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
      <w:r><w:t>    return sum(values[-window:]) / window</w:t></w:r></w:p>
    <w:sectPr/>
  </w:body>
</w:document>"""

STYLES = f"""<w:styles xmlns:w="{W}">
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>
  <w:style w:type="paragraph" w:styleId="SourceCode"><w:name w:val="Source Code"/></w:style>
</w:styles>"""

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def write_docx(path: Path) -> None:
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", RELS)
        archive.writestr("word/document.xml", DOCUMENT)
        archive.writestr("word/styles.xml", STYLES)


def write_pdf(path: Path) -> None:
    """第 1 页有文字层、第 2 页是扫描页（无文字层）——用来固定"部分成功"的行为。"""
    import io

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=420, height=560)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 40 480 Td (Chapter 7 Sampling) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_blank_page(width=420, height=560)

    # 用 pypdf 重新读写一遍，确保文件结构规范
    buffer = io.BytesIO()
    writer.write(buffer)
    reader = PdfReader(io.BytesIO(buffer.getvalue()))
    final = PdfWriter()
    for item in reader.pages:
        final.add_page(item)
    with path.open("wb") as handle:
        final.write(handle)


def main() -> int:
    TARGET.mkdir(parents=True, exist_ok=True)
    docx_path = TARGET / "textbook-chapter.docx"
    pdf_path = TARGET / "mixed-scan.pdf"
    write_docx(docx_path)
    write_pdf(pdf_path)
    for path in (docx_path, pdf_path):
        print(f"  {path.relative_to(ROOT)}  {path.stat().st_size} 字节")
    print("[注意] 语料是**提交进仓库**的固定样本；改动它会改变评测基线，需显式更新基线。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
