"""Loss-aware Office/PDF extraction; files are data, never instructions.

Native formula XML and table cells survive conversion. Cached Word TOCs are
retained separately so they do not become duplicate curriculum headings.
"""
from __future__ import annotations

import ast
import hashlib
import io
import json
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

from .core import AppError
from .omml_latex import omml_to_latex

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
      "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
      "v": "urn:schemas-microsoft-com:vml",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _xml(raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise AppError(422, "UNSAFE_XML", "教材 XML 含不允许的实体声明")
    try:
        return ET.fromstring(raw, ET.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    except ET.XMLSyntaxError as exc:
        raise AppError(422, "INVALID_XML", "教材 XML 内容损坏") from exc


def _name(node):
    return ET.QName(node).localname if isinstance(node.tag, str) else "comment"


def _text(node):
    return "".join("\t" if _name(t) == "tab" else "\n" if _name(t) == "br" else t.text or ""
                   for t in node.xpath(".//w:t | .//m:t | .//w:tab | .//w:br", namespaces=NS))


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _is_code_style(value):
    return re.sub(r"[\s_-]+", "", value or "").casefold() in {
        "sourcecode", "code", "python", "pythoncode", "代码", "源代码", "代码块",
    }


def _style_key(value):
    return re.sub(r"[\s_-]+", "", value or "").casefold()


def _fallback_heading_level(text):
    """Infer only standalone titles when Word supplies no outline metadata."""
    text = text.strip()
    if (len(text) > 120 or "\n" in text or re.search(r"[。；;！!]", text) or
            re.search(r"\t\s*(?:\d+|[ivxlcdm]+)\s*$", text, re.I)):
        return None
    chapter = re.match(r"^第[一二三四五六七八九十百\d]+章(?:\s+|[：:])(.+)$", text)
    numbered = re.match(r"^(\d+(?:\.\d+)+)\s+(\S.*)$", text)
    title = chapter.group(1) if chapter else numbered.group(2) if numbered else None
    if title is None or re.match(r"^(?:节|章)(?:\s|已|曾|中|的|所|介|提|给|讨|说|展)", title):
        return None
    return 0 if chapter else min(8, numbered.group(1).count("."))


def _split_embedded_heading(block):
    # Some Word exports append a Markdown heading to the final sentence of a section.
    if block.block_type != "paragraph" or block.payload:
        return [block]
    match = re.search(r"(?:^|(?<=[。！？.!?])[^\S\n]+|\n[ \t]*)(#{2,6})[ \t]+(\d+(?:\.\d+)+[ \t]+[^\r\n]{1,115})\s*\Z", block.text)
    if not match:
        return [block]
    title = match[2].strip()
    level = _fallback_heading_level(title)
    if level is None or level != len(match[1]) - 1:
        return [block]
    prefix = block.text[:match.start()].rstrip()
    heading = block.model_copy(update={"text": title, "block_type": "heading", "outline_level": level,
        "block_id": block.block_id + "_heading" if prefix else block.block_id,
        "source_anchor": block.source_anchor + ":heading" if prefix else block.source_anchor})
    return ([block.model_copy(update={"text": prefix})] if prefix else []) + [heading]


def _printed_toc_paragraph(p, text, style_keys):
    # Cached TOC content controls are retained separately below. Hand-built
    # printed contents remain ordinary source paragraphs, including page text.
    if (any(re.fullmatch(r"toc(?:heading|\d*)|目录\d*|tableofcontents", key) for key in style_keys)
            or _style_key(text) in {"目录", "contents", "tableofcontents"}):
        return True
    page_suffix = re.search(r"\t\s*(?:\d+|[ivxlcdm]+)\s*$", text, re.I)
    return bool(page_suffix and any(tab.get(f"{{{NS['w']}}}val") == "right" and
                tab.get(f"{{{NS['w']}}}leader") in {"dot", "middleDot", "hyphen", "underscore"}
                for tab in p.findall("w:pPr/w:tabs/w:tab", NS)))


def _annotate_code_groups(blocks):
    """Identify source cells without merging paragraphs or executing their text.

    Pandoc Word files use SourceCode for both Python and printed results. A
    preceding output label therefore takes precedence over Python syntax, even
    when that output happens to be valid assignment syntax. Incomplete or other
    languages stay display-only; no indentation or source text is repaired.
    """
    output_label = re.compile(
        r"^(?:(?:运行|真实|预期|参考|示例|主要|程序)(?:结果|输出)|输出)"
        r"(?:的关键部分)?(?:为)?(?:（[^）]*）|\([^)]*\))?\s*[：:]?\s*$"
        r"|^(?:(?:expected|sample|program)\s+)?output\s*:?\s*$", re.I,
    )
    index = 0
    previous = ""
    while index < len(blocks):
        block = blocks[index]
        if block.block_type != "code":
            if block.text.strip():
                previous = block.text.strip()
            index += 1
            continue
        end = index + 1
        while end < len(blocks) and blocks[end].block_type == "code":
            end += 1
        group = blocks[index:end]
        text = "\n".join(item.text for item in group)
        role, language = "unclassified", "text"
        if output_label.fullmatch(previous):
            role = "output"
        else:
            try:
                parsed = ast.parse(text)
                if any(not isinstance(statement, ast.Expr) or
                       not isinstance(statement.value, (ast.Constant, ast.Name))
                       for statement in parsed.body):
                    role, language = "source", "python"
            except (SyntaxError, ValueError, RecursionError):
                pass
        for item in group:
            item.payload.update(language=language, code_role=role, code_group=block.block_id)
        previous = text.strip()
        index = end


def _math_transform():
    """Use a locally installed, trusted Office stylesheet when available.

    The stylesheet is never obtained from the document or copied into the repo.
    Unsupported deployments retain OMML for review instead of inventing LaTeX.
    """
    candidates = [os.getenv("OMML2MML_XSL", "")]
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        if os.getenv(variable):
            candidates.append(str(Path(os.environ[variable]) / "Microsoft Office/root/Office16/OMML2MML.XSL"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                return ET.XSLT(_xml(Path(candidate).read_bytes()), access_control=ET.XSLTAccessControl.DENY_ALL)
            except (ET.Error, OSError):
                continue
    return None


def _math_structure(node):
    result = {"type": _name(node)}
    if node.attrib:
        result["attributes"] = {ET.QName(k).localname: v for k, v in node.attrib.items()}
    if node.text and node.text.strip():
        result["text"] = node.text
    children = [_math_structure(child) for child in node if isinstance(child.tag, str)]
    if children:
        result["children"] = children
    return result


def parse_docx(raw: bytes, filename: str):
    try:
        return _parse_docx(raw, filename)
    except AppError:
        raise
    except (BadZipFile, KeyError, ValueError, ET.Error, RuntimeError) as exc:
        raise AppError(422, "INVALID_DOCX", "DOCX 内容损坏或含不支持的结构") from exc


def _parse_docx(raw: bytes, filename: str):
    from .qmd import SourceBlock, SourceDocument, _directory, _id, _utc_iso

    try:
        archive = ZipFile(io.BytesIO(raw))
    except BadZipFile as exc:
        raise AppError(422, "INVALID_DOCX", "DOCX 文件不是有效的 Office 文档") from exc
    with archive:
        names = set(archive.namelist())
        if sum(x.file_size for x in archive.infolist()) > 200 * 1024 * 1024:
            raise AppError(413, "DOCUMENT_TOO_LARGE", "文档解压后超过 200 MB 上限")
        if "word/document.xml" not in names:
            raise AppError(422, "INVALID_DOCX", "DOCX 缺少主文档内容")
        root = _xml(archive.read("word/document.xml"))
        body = root.find("w:body", NS)
        if body is None:
            raise AppError(422, "EMPTY_DOCUMENT", "DOCX 没有正文")
        digest = _hash(raw)
        warnings, blocks, toc = [], [], []
        styles, code_styles, style_names = {}, set(), {}
        if "word/styles.xml" in names:
            for style in _xml(archive.read("word/styles.xml")):
                sid = style.get(f"{{{NS['w']}}}styleId")
                outline = style.find("w:pPr/w:outlineLvl", NS)
                parent = style.find("w:basedOn", NS)
                display_name = style.find("w:name", NS)
                style_names[sid] = _style_key(display_name.get(f"{{{NS['w']}}}val")) if display_name is not None else ""
                if _is_code_style(sid) or (display_name is not None and
                        _is_code_style(display_name.get(f"{{{NS['w']}}}val"))):
                    code_styles.add(sid)
                styles[sid] = (outline.get(f"{{{NS['w']}}}val") if outline is not None else None,
                               parent.get(f"{{{NS['w']}}}val") if parent is not None else None)
        rels = {}
        if "word/_rels/document.xml.rels" in names:
            for rel in _xml(archive.read("word/_rels/document.xml.rels")):
                target = rel.get("Target", "")
                external = rel.get("TargetMode") == "External"
                path = PurePosixPath("word") / target
                asset = str(path) if not external and ".." not in path.parts and str(path) in names else None
                rels[rel.get("Id")] = {"target": target, "external": external,
                    "type": rel.get("Type", "").rsplit("/", 1)[-1], "asset_path": asset,
                    "media_type": mimetypes.guess_type(target)[0]}
        if any(x["external"] for x in rels.values()):
            warnings.append("文档外部关系不会被访问")
        paragraphs = root.findall(".//w:p", NS)
        indexes = {p: i for i, p in enumerate(paragraphs, 1)}
        transform = _math_transform()
        accounted, formula_count = set(), 0

        def paragraph(p):
            nonlocal formula_count
            idx = indexes[p]
            accounted.add(idx)
            math = []
            for formula in p.findall(".//m:oMath", NS):
                mathml = None
                if transform is not None:
                    try:
                        mathml = ET.tostring(transform(formula), encoding="unicode")
                    except ET.Error:
                        pass
                # T1.3：LaTeX 是**单一真源**。原先这里只有 OMML / MathML（后者还要靠本机
                # 装的 Office 的 XSLT）和结构转储，于是发布课件只能回退到线性文本。
                latex, latex_supported = omml_to_latex(formula)
                math.append({"linear_text_not_rendering": _text(formula), "latex": latex,
                             "latex_supported": latex_supported,
                             "omml": ET.tostring(formula, encoding="unicode"), "mathml": mathml,
                             "structure": _math_structure(formula)})
            formula_count += len(math)
            refs = p.xpath(".//a:blip/@r:embed | .//v:imagedata/@r:id", namespaces=NS)
            payload = {}
            if math:
                payload["native_math"] = math
                # Emit the source order of inline runs and formula objects.
                inline, cursor = [], 0
                def walk(node):
                    nonlocal cursor
                    if node.tag == f"{{{NS['m']}}}oMath":
                        entry = math[cursor]
                        inline.append({"type": "math", "text": entry["linear_text_not_rendering"],
                                       "latex": entry["latex"], "mathml": entry["mathml"]})
                        cursor += 1
                    elif node.tag == f"{{{NS['w']}}}t":
                        inline.append({"type": "text", "text": node.text or ""})
                    elif node.tag in (f"{{{NS['w']}}}br", f"{{{NS['w']}}}tab"):
                        inline.append({"type": "text", "text": "\n" if _name(node) == "br" else "\t"})
                    else:
                        for child in node:
                            walk(child)
                walk(p)
                payload["inline"] = inline
            if refs:
                payload["image_refs"] = [{"relationship_id": rid, **rels.get(rid, {})} for rid in refs]
            style_node = p.find("w:pPr/w:pStyle", NS)
            sid = style_node.get(f"{{{NS['w']}}}val") if style_node is not None else "Normal"
            explicit = p.find("w:pPr/w:outlineLvl", NS)
            level = explicit.get(f"{{{NS['w']}}}val") if explicit is not None else None
            parent, visited = sid, set()
            code_style = _is_code_style(sid)
            style_keys = {_style_key(sid)}
            while parent in styles and parent not in visited:
                visited.add(parent)
                style_keys.update((_style_key(parent), style_names.get(parent, "")))
                code_style = code_style or parent in code_styles
                inherited_level, parent = styles[parent]
                if level is None:
                    level = inherited_level
            plain = _text(p)
            printed_toc = _printed_toc_paragraph(p, plain, style_keys)
            if printed_toc:
                level = None
                payload["source_role"] = "table_of_contents"
            elif level is None and not code_style and not style_keys.intersection({"bodytext", "firstparagraph", "compact"}):
                level = _fallback_heading_level(plain)
            level = int(level) if level is not None and str(level).isdigit() and int(level) < 9 else None
            typ = ("heading" if level is not None else "formula" if math else
                   "figure" if refs and not plain.strip() else "code" if code_style and not refs else "paragraph")
            anchor = f"{digest[:12]}:p{idx}"
            return {"block_id": f"src_p_{idx}", "block_type": typ, "text": plain,
                    "source_anchor": anchor, "source_hash": _hash(ET.tostring(p)),
                    "outline_level": level, "style_id": sid, "payload": payload,
                    "needs_review": any(not item["latex"] or not item["latex_supported"] for item in math)}

        table_count = 0
        def walk_body(container):
            nonlocal table_count
            for child in container:
                kind = _name(child)
                if kind == "p":
                    blocks.extend(_split_embedded_heading(SourceBlock(**paragraph(child))))
                elif kind == "tbl":
                    table_count += 1
                    rows = []
                    for row in child.findall("w:tr", NS):
                        cells = []
                        for cell in row.findall("w:tc", NS):
                            entries = [paragraph(p) for p in cell.findall(".//w:p", NS)]
                            span, merge = cell.find("w:tcPr/w:gridSpan", NS), cell.find("w:tcPr/w:vMerge", NS)
                            cells.append({"text": "\n".join(p["text"] for p in entries),
                                          "grid_span": int(span.get(f"{{{NS['w']}}}val", "1")) if span is not None else 1,
                                          "vmerge": merge.get(f"{{{NS['w']}}}val", "continue") if merge is not None else None,
                                          "paragraphs": entries,
                                          "native_math": [formula for entry in entries for formula in entry["payload"].get("native_math", [])]})
                        rows.append(cells)
                    blocks.append(SourceBlock(block_id=f"src_table_{table_count}", block_type="table",
                        text="\n".join("\t".join(c["text"] for c in row) for row in rows),
                        source_anchor=f"{digest[:12]}:table{table_count}", source_hash=_hash(ET.tostring(child)),
                        payload={"rows": rows}, needs_review=bool(child.findall(".//w:tbl", NS))))
                elif kind == "sdt":
                    gallery = child.find("w:sdtPr/w:docPartObj/w:docPartGallery", NS)
                    if gallery is not None and gallery.get(f"{{{NS['w']}}}val") == "Table of Contents":
                        toc.extend({"text": _text(p), "source_anchor": f"{digest[:12]}:p{indexes[p]}"} for p in child.findall(".//w:p", NS))
                    else:
                        content = child.find("w:sdtContent", NS)
                        if content is not None:
                            walk_body(content)
                elif kind in {"customXml", "ins"}:
                    walk_body(child)
                elif kind not in {"sectPr", "bookmarkStart", "bookmarkEnd", "proofErr", "del", "comment"}:
                    warnings.append(f"未处理的 Word 容器：{kind}")
        walk_body(body)
        _annotate_code_groups(blocks)
        missing = len(paragraphs) - len(accounted) - len(toc)
        if missing:
            warnings.append(f"有 {missing} 个段落需人工复核（文本框或特殊容器）")
        # T1.3：以 LaTeX 为准报告渲染风险（MathML 只是交叉校验，缺了不影响主路径）。
        unsupported_math = [item for block in blocks
                            for item in (block.payload.get("native_math") or [])
                            if not item.get("latex") or not item.get("latex_supported")]
        if unsupported_math:
            warnings.append(f"有 {len(unsupported_math)} 个公式未能转成 LaTeX，课件里会显示为线性文本；"
                            "OMML 原文已保留，请教师逐条核对")
        if transform is None and formula_count and not unsupported_math:
            warnings.append("未配置本机 OMML2MML.XSL：MathML 交叉校验不可用（不影响 LaTeX 主路径）")
        if not blocks:
            raise AppError(422, "EMPTY_DOCUMENT", "教材没有可解析内容")
        summary = {"paragraphs": len(accounted), "main_document_paragraphs": len(paragraphs),
                   "tables": table_count, "blocks": len(blocks), "media_files": sum(n.startswith("word/media/") and not n.endswith("/") for n in names),
                   "native_math_objects": len(root.findall(".//m:oMath", NS)), "preserved_math_objects": formula_count,
                   "toc_paragraphs_preserved_separately": len(toc), "table_of_contents": toc,
                   "python_code_groups": len({b.payload["code_group"] for b in blocks if b.payload.get("language") == "python"}),
                   "code_output_groups": len({b.payload["code_group"] for b in blocks if b.payload.get("code_role") == "output"}),
                   "unaccounted_paragraphs": missing,
                   "non_whitespace_extracted_characters": len(re.sub(r"\s", "", "".join(b.text for b in blocks)))}
        return SourceDocument(source_document_id=_id("src"), filename=filename,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            source_sha256=digest, file_bytes=len(raw), parsed_at=_utc_iso(), summary=summary,
            warnings=sorted(set(warnings)), blocks=blocks, directory=_directory(blocks))


def parse_pdf(raw: bytes, filename: str):
    from pypdf import PdfReader
    from .qmd import SourceBlock, SourceDocument, _directory, _id, _utc_iso
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and not reader.decrypt(""):
            raise AppError(422, "PDF_ENCRYPTED", "请上传未加密的 PDF")
        pages = [page.extract_text() or "" for page in reader.pages]
    except AppError:
        raise
    except Exception as exc:
        raise AppError(422, "INVALID_PDF", "PDF 内容无法解析") from exc
    blocks = []
    digest = _hash(raw)
    empty = []
    for page_number, text in enumerate(pages, 1):
        if not text.strip():
            empty.append(page_number)
        for line_number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            heading = bool(re.match(r"^(第[一二三四五六七八九十百\d]+章|\d+(?:\.\d+)+\s)", line.strip()))
            blocks.append(SourceBlock(block_id=f"src_page_{page_number}_{line_number}",
                block_type="heading" if heading else "paragraph", text=line,
                source_anchor=f"{digest[:12]}:page{page_number}:line{line_number}",
                source_hash=_hash(line.encode()), outline_level=0 if heading else None,
                payload={"page": page_number}, needs_review=True))
    if not blocks:
        # 如实说明，并**给出可执行的下一步**：平台里有 OCR 通道（队列 + 命令行工人），
        # 只是"需要 DSH 的那一步"不能在 Web 进程树里跑（实测 initialize 超时）。
        raise AppError(422, "PDF_OCR_REQUIRED",
                       "这份 PDF 整份都没有可提取文字（扫描版）。在「确认目录」页把它**排进识别队列**，"
                       "在服务器上运行一次 tools/ocr_worker.py 完成识别，回到页面点「并入课件」，"
                       "再重新生成即可包含这些页（识别文本可用于整理，公式仍需教师复核）。")
    warnings = ["PDF 按页提取文本；图片、表格与公式版式需教师复核"]
    if empty:
        warnings.append("第 " + ", ".join(map(str, empty)) + " 页没有可提取文字（扫描页）："
                        "这些页的内容默认不会进入课件。在「确认目录」页把这份 PDF 排进识别队列，"
                        "服务器上运行一次 tools/ocr_worker.py，回到页面点「并入课件」再重新生成即可；"
                        "识别文本可用于整理，公式仍需教师复核。")
    return SourceDocument(source_document_id=_id("src"), filename=filename, media_type="application/pdf",
        source_sha256=digest, file_bytes=len(raw), parsed_at=_utc_iso(),
        summary={"pages": len(pages), "blocks": len(blocks), "paragraphs": len(blocks), "tables": 0, "ocr_required_pages": empty},
        warnings=warnings, blocks=blocks, directory=_directory(blocks))


def parse_doc(raw: bytes, filename: str):
    from .qmd import _parse_plain_text
    if not raw.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise AppError(422, "INVALID_DOC", "文件不是有效的旧版 Word DOC；请勿只修改扩展名")
    converter = _converter("soffice") or _converter("libreoffice")
    with tempfile.TemporaryDirectory(prefix="jinke-doc-") as folder:
        source_path = Path(folder) / "source.doc"
        source_path.write_bytes(raw)
        if converter:
            try:
                subprocess.run([converter, "-env:UserInstallation=" + (Path(folder) / "profile").as_uri(),
                    "--headless", "--convert-to", "docx", "--outdir", folder, str(source_path)],
                    check=True, capture_output=True, timeout=90)
                converted = source_path.with_suffix(".docx").read_bytes()
                source = parse_docx(converted, filename)
                old_digest = source.source_sha256
                source.source_sha256 = _hash(raw)
                source.file_bytes, source.media_type = len(raw), "application/msword"
                def rebase(value):
                    if isinstance(value, str):
                        return value.replace(old_digest[:12] + ":", source.source_sha256[:12] + ":")
                    if isinstance(value, list):
                        return [rebase(x) for x in value]
                    if isinstance(value, dict):
                        return {k: rebase(v) for k, v in value.items()}
                    return value
                for block in source.blocks:
                    block.source_anchor = rebase(block.source_anchor)
                    block.payload = rebase(block.payload)
                source.summary = rebase(source.summary)
                source.directory = __import__("app.qmd", fromlist=["_directory"])._directory(source.blocks)
                source._converted_docx_bytes = converted
                source.warnings.append("DOC 已通过 LibreOffice 转换；请复核原版式")
                return source
            except (subprocess.SubprocessError, OSError) as exc:
                raise AppError(422, "DOC_CONVERSION_FAILED", "旧版 Word 转换失败，请另存为 DOCX 后重试") from exc
        converter = _converter("antiword") or _converter("catdoc")
        if converter:
            try:
                command = [converter]
                if Path(converter).stem.lower() == "antiword":
                    command.extend(["-m", "UTF-8.txt", "-w", "0"])
                result = subprocess.run(command + [str(source_path)], check=True, capture_output=True, timeout=30)
            except (subprocess.SubprocessError, OSError) as exc:
                raise AppError(422, "DOC_CONVERSION_FAILED", "旧版 Word 转换失败") from exc
            return _parse_plain_text(raw, filename, "application/msword", extracted_text=result.stdout.decode("utf-8", errors="replace"),
                warning="DOC 仅提取文本；图片、公式与表格需复核。建议安装 LibreOffice 或另存为 DOCX。")
    raise AppError(422, "DOC_PARSER_UNAVAILABLE", "服务器需安装 LibreOffice（推荐）或 antiword 才能导入 .doc")


def _converter(name: str) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    # Windows installations do not always expose helper binaries on PATH.
    relative = {"soffice": "LibreOffice/program/soffice.exe",
                "antiword": "Git/mingw64/bin/antiword.exe"}.get(name)
    if relative:
        for variable in ("ProgramFiles", "ProgramFiles(x86)"):
            root = os.getenv(variable)
            if root and (Path(root) / relative).is_file():
                return str(Path(root) / relative)
    return None
