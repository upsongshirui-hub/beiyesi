import io
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from pypdf import PdfReader, PdfWriter

from app.core import AppError
from app.source_parser import parse_doc, parse_docx, parse_pdf
from app.qmd import DirectoryConfirmation, _provider_qmd, build_qmd


def docx(body, styles=None):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", '''<w:document
            xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">
            <w:body>''' + body + "</w:body></w:document>")
        if styles is not None:
            archive.writestr("word/styles.xml", '''<w:styles
                xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'''
                + styles + "</w:styles>")
    return data.getvalue()


def test_containers_tables_and_native_math_remain_traceable():
    source = parse_docx(docx('''
        <w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>
          <w:sdtContent><w:p><w:r><w:t>Cached contents</w:t></w:r></w:p></w:sdtContent></w:sdt>
        <w:sdt><w:sdtContent><w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:r><w:t>Lesson</w:t></w:r></w:p></w:sdtContent></w:sdt>
        <w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:t>Value </w:t></w:r>
          <m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num><m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>
        </w:p></w:tc></w:tr></w:tbl>'''), "lesson.docx")
    assert source.summary["main_document_paragraphs"] == 3
    assert source.summary["paragraphs"] == 2
    assert source.summary["unaccounted_paragraphs"] == 0
    assert source.summary["toc_paragraphs_preserved_separately"] == 1
    assert source.directory[0].title == "Lesson"
    assert source.summary["preserved_math_objects"] == 1
    cell = source.blocks[1].payload["rows"][0][0]
    assert cell["grid_span"] == 2
    formula = cell["paragraphs"][0]["payload"]["native_math"][0]
    assert "<m:f>" in formula["omml"]
    assert cell["paragraphs"][0]["source_anchor"].endswith(":p3")


def test_docx_rejects_external_entities_before_xml_parse():
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("word/document.xml", b'<!DOCTYPE x [<!ENTITY a SYSTEM "file:///private">]><x>&a;</x>')
    with pytest.raises(AppError) as error:
        parse_docx(data.getvalue(), "unsafe.docx")
    assert error.value.code == "UNSAFE_XML"


def test_qmd_heading_formula_keeps_readable_title_and_valid_payload():
    import json
    from app.qmd import QmdBlock, QmdDocument, serialize_qmd
    payload = {"text": "标题 x", "native_math": [{"structure": {"type": "r", "text": "x"}}]}
    qmd = QmdDocument(source_document_version="fixture", blocks=[QmdBlock(
        block_id="heading_one", block_type="heading", content=payload,
        source_anchor=["fixture:p1"], source_hash="a" * 64, heading_level=2)])
    serialized = serialize_qmd(qmd)
    assert "## 标题 x\n" in serialized
    encoded = serialized.split("```json\n", 1)[1].split("\n```", 1)[0]
    assert json.loads(encoded) == payload


def test_scanned_pdf_is_not_reported_as_successful_text_import():
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    data = io.BytesIO()
    writer.write(data)
    with pytest.raises(AppError) as error:
        parse_pdf(data.getvalue(), "scanned.pdf")
    assert error.value.code == "PDF_OCR_REQUIRED"
    # 文案要给**可执行的下一步**（OCR 通道是"排队 + 命令行工人"），而不是笼统说"不支持"。
    assert "ocr_worker.py" in error.value.message
    assert "扫描版" in error.value.message


def _text_page_pdf(text="Chapter 1 Introduction"):
    """造一个**真的有文字层**的最小 PDF：标准字体，无需嵌入字体文件。"""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 40 200 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def _mixed_pdf():
    """第 1 页有文字层、第 2 页是扫描页（无文字层）。"""
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(_text_page_pdf())))
    writer.add_blank_page(width=300, height=300)
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def test_a_partly_scanned_pdf_keeps_usable_text_and_lists_the_problem_pages():
    """T1.4：可用块先给教师，问题页列清单——而不是整份拒绝。"""
    source = parse_pdf(_mixed_pdf(), "mixed.pdf")
    assert source.blocks, "有文字层的那一页必须仍然产出可用块"
    assert source.summary["pages"] == 2
    assert source.summary["ocr_required_pages"] == [2]
    joined = " ".join(source.warnings)
    assert "第 2 页" in joined, "要点名是哪一页"
    assert "不会进入课件" in joined, "要说清后果，而不是只说'需 OCR'"
    # 同样要给可执行的下一步（排队 + 命令行工人），不要含糊其辞
    assert "ocr_worker.py" in joined


def test_legacy_doc_requires_real_signature_and_explicit_converter(monkeypatch):
    with pytest.raises(AppError) as error:
        parse_doc(b"renamed text", "fake.doc")
    assert error.value.code == "INVALID_DOC"
    monkeypatch.setattr("app.source_parser._converter", lambda name: None)
    with pytest.raises(AppError) as error:
        parse_doc(bytes.fromhex("d0cf11e0a1b11ae1") + b"test", "old.doc")
    assert error.value.code == "DOC_PARSER_UNAVAILABLE"


def test_docx_comments_are_ignored_and_malformed_table_metadata_is_a_422():
    source = parse_docx(docx('''<!-- preserved editor comment -->
        <w:p><w:r><w:t>Ordinary paragraph</w:t></w:r></w:p>'''), "comment.docx")
    assert source.blocks[0].text == "Ordinary paragraph"
    assert source.summary["unaccounted_paragraphs"] == 0
    with pytest.raises(AppError) as error:
        parse_docx(docx('''<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="invalid"/></w:tcPr>
          <w:p><w:r><w:t>Cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'''), "bad.docx")
    assert error.value.status_code == 422
    assert error.value.code == "INVALID_DOCX"


def test_compact_model_input_retains_fraction_structure_in_paragraphs_and_tables(monkeypatch):
    monkeypatch.setattr("app.source_parser._math_transform", lambda: None)
    fraction = '''<m:oMath><m:f><m:num><m:r><m:t>1</m:t></m:r></m:num>
       <m:den><m:r><m:t>2</m:t></m:r></m:den></m:f></m:oMath>'''
    source = parse_docx(docx('<w:p>' + fraction + '</w:p><w:tbl><w:tr><w:tc><w:p>' +
                            fraction + '</w:p></w:tc></w:tr></w:tbl>'), "fractions.docx")
    compact = _provider_qmd(build_qmd(source, DirectoryConfirmation()))
    for block in compact["blocks"]:
        payload = json.loads(block["content"])
        math = payload["native_math"][0] if "native_math" in payload else payload["rows"][0][0]["native_math"][0]
        assert math["linear_text_not_rendering"] == "12"
        structure = math["structure"]
        assert structure == "(f (num 1) (den 2))"


def test_legacy_doc_conversion_rebases_nested_and_toc_source_anchors(monkeypatch):
    converted = docx('''
      <w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>
      <w:sdtContent><w:p><w:r><w:t>Cached contents</w:t></w:r></w:p></w:sdtContent></w:sdt>
      <w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:r><w:t>Lesson</w:t></w:r></w:p>
      <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>''')
    def convert(arguments, **kwargs):
        Path(arguments[-1]).with_suffix(".docx").write_bytes(converted)
    monkeypatch.setattr("app.source_parser._converter", lambda name: "mock-soffice" if name == "soffice" else None)
    monkeypatch.setattr("app.source_parser.subprocess.run", convert)
    raw = bytes.fromhex("d0cf11e0a1b11ae1") + b"doc conversion fixture"
    source = parse_doc(raw, "old.doc")
    prefix = hashlib.sha256(raw).hexdigest()[:12] + ":"
    assert source.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert source.file_bytes == len(raw)
    assert all(block.source_anchor.startswith(prefix) for block in source.blocks)
    assert source.blocks[1].payload["rows"][0][0]["paragraphs"][0]["source_anchor"].startswith(prefix)
    assert source.summary["table_of_contents"][0]["source_anchor"].startswith(prefix)
    assert source.directory[0].source_anchor.startswith(prefix)
    assert source._converted_docx_bytes == converted


def test_python_cells_preserve_linebreaks_indentation_and_every_source_anchor():
    source = parse_docx(docx('''
      <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
        <w:r><w:t>def forecast(values):</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
        <w:r><w:tab/><w:t>return sum(values) / len(values)</w:t><w:br/>
          <w:t>print(forecast([2, 4]))</w:t></w:r></w:p>
      <w:p><w:r><w:t>Body between cells.</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
        <w:r><w:t xml:space="preserve">x = [1, 2]\nprint(x)</w:t></w:r></w:p>'''), "cells.docx")
    assert source.summary["paragraphs"] == 4
    assert source.summary["blocks"] == 4
    assert source.summary["unaccounted_paragraphs"] == 0
    assert source.summary["python_code_groups"] == 2
    assert source.blocks[1].text == "\treturn sum(values) / len(values)\nprint(forecast([2, 4]))"
    assert [b.source_anchor.rsplit(":", 1)[1] for b in source.blocks] == ["p1", "p2", "p3", "p4"]
    assert source.blocks[0].payload == source.blocks[1].payload == {
        "language": "python", "code_role": "source", "code_group": "src_p_1",
    }
    assert source.blocks[3].payload["code_group"] == "src_p_4"
    qmd = build_qmd(source, DirectoryConfirmation())
    assert len(qmd.blocks) == len(source.blocks)
    assert qmd.blocks[1].content["text"] == source.blocks[1].text
    assert qmd.blocks[1].content["code_group"] == "src_p_1"
    assert qmd.blocks[1].source_hash == source.blocks[1].source_hash


@pytest.mark.parametrize("label", ["运行结果：", "运行结果为：", "真实输出：", "运行输出（种子 2026）：",
                                  "输出的关键部分为：", "主要输出为：", "Expected output:"])
def test_code_style_output_is_not_misidentified_as_executable_python(label):
    source = parse_docx(docx(f'''
      <w:p><w:r><w:t>{label}</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="SourceCode"/></w:pPr>
        <w:r><w:t>MAE = 28.000</w:t></w:r></w:p>'''), "output.docx")
    assert source.blocks[1].block_type == "code"
    assert source.blocks[1].payload == {"language": "text", "code_role": "output", "code_group": "src_p_2"}
    assert source.summary["python_code_groups"] == 0
    assert source.summary["code_output_groups"] == 1


def test_inherited_code_style_is_recognized_but_prose_and_other_languages_are_not_python():
    styles = '''<w:style w:styleId="NamedCode"><w:name w:val="Source Code"/></w:style>
      <w:style w:styleId="ChildCode"><w:basedOn w:val="NamedCode"/></w:style>'''
    source = parse_docx(docx('''
      <w:p><w:pPr><w:pStyle w:val="ChildCode"/></w:pPr><w:r><w:t>print(3)</w:t></w:r></w:p>
      <w:p><w:r><w:t>print(4)</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="ChildCode"/></w:pPr><w:r><w:t>const x = 1;</w:t></w:r></w:p>''',
      styles), "styles.docx")
    assert source.blocks[0].payload["language"] == "python"
    assert source.blocks[1].block_type == "paragraph"
    assert source.blocks[1].payload == {}
    assert source.blocks[2].payload["code_role"] == "unclassified"
    assert source.blocks[2].text == "const x = 1;"


def test_printed_toc_keeps_text_and_anchors_without_duplicate_navigation_headings():
    raw = docx('''
      <w:p><w:pPr><w:pStyle w:val="TOCHeading"/><w:outlineLvl w:val="0"/></w:pPr>
        <w:r><w:t>目录</w:t></w:r></w:p>
      <w:p><w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/></w:tabs></w:pPr>
        <w:r><w:t>第8章 经济网络分析</w:t><w:tab/><w:t>2</w:t></w:r></w:p>
      <w:p><w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/></w:tabs></w:pPr>
        <w:r><w:tab/><w:t>8.2 网络基础</w:t><w:tab/><w:t>9</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="ContentsEntry"/></w:pPr>
        <w:r><w:t>8.3 自定义目录条目</w:t><w:tab/><w:t>12</w:t></w:r></w:p>
      <w:p><w:r><w:t>第8章 经济网络分析</w:t></w:r></w:p>
      <w:p><w:r><w:t>8.2 网络基础</w:t></w:r></w:p>''',
      '''<w:style w:styleId="ContentsEntry"><w:name w:val="TOC 1"/>
         <w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>''')
    source = parse_docx(raw, "printed-toc.docx")
    assert source.source_sha256 == hashlib.sha256(raw).hexdigest()
    assert source.summary["paragraphs"] == source.summary["blocks"] == 6
    assert source.summary["unaccounted_paragraphs"] == 0
    assert source.summary["toc_paragraphs_preserved_separately"] == 0
    assert all(b.block_type == "paragraph" and b.outline_level is None for b in source.blocks[:4])
    assert all(b.payload["source_role"] == "table_of_contents" for b in source.blocks[:4])
    assert source.blocks[2].text.endswith("8.2 网络基础\t9")
    assert [b.source_anchor.rsplit(":", 1)[1] for b in source.blocks] == [f"p{i}" for i in range(1, 7)]
    assert [(b.block_id, b.text) for b in source.blocks if b.block_type == "heading"] == [
        ("src_p_5", "第8章 经济网络分析"), ("src_p_6", "8.2 网络基础")]
    assert source.directory[0].source_anchor == source.blocks[4].source_anchor


def test_numbered_references_are_body_text_and_retain_inline_math():
    source = parse_docx(docx('''
      <w:p><w:r><w:t>8.2.4 核心—边缘结构</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="FirstParagraph"/></w:pPr><w:r>
        <w:t>8.2.4 节已介绍过核心—边缘结构的形态，这里给出识别方法。模式矩阵 </w:t></w:r>
        <m:oMath><m:r><m:t>Δ</m:t></m:r></m:oMath><w:r><w:t>：</w:t></w:r></w:p>
      <w:p><w:r><w:t>8.2.4 节已介绍此方法</w:t></w:r></w:p>
      <w:p><w:r><w:t>8.2.4 为一个章节编号。后面是正文。</w:t></w:r></w:p>
      <w:p><w:pPr><w:pStyle w:val="BodyText"/></w:pPr><w:r><w:t>8.2.4 讨论网络</w:t></w:r></w:p>
      <w:p><w:pPr><w:outlineLvl w:val="2"/></w:pPr><w:r><w:t>8.3 这是明确指定的大纲标题；保留它</w:t></w:r></w:p>'''),
      "references.docx")
    assert source.summary["paragraphs"] == 6
    assert source.summary["preserved_math_objects"] == 1
    assert source.summary["unaccounted_paragraphs"] == 0
    assert [b.block_type for b in source.blocks] == ["heading", "formula", "paragraph", "paragraph", "paragraph", "heading"]
    assert source.blocks[1].text.endswith("矩阵 Δ：")
    assert source.blocks[1].payload["native_math"][0]["linear_text_not_rendering"] == "Δ"
    assert [b.block_id for b in source.blocks if b.block_type == "heading"] == ["src_p_1", "src_p_6"]
