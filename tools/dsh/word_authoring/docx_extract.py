"""Extract source evidence without executing document code or losing OMML."""
import json
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZipFile
import xml.etree.ElementTree as ET

source, destination = map(Path, sys.argv[1:3])
destination.mkdir(parents=True, exist_ok=True)
ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main", "m": "http://schemas.openxmlformats.org/officeDocument/2006/math"}
blocks, media, parts = [], [], []
with ZipFile(source) as archive:
    for item in archive.infolist():
        name = PurePosixPath(item.filename)
        if name.is_absolute() or ".." in name.parts or item.is_dir():
            continue
        if item.file_size > 100_000_000:
            raise ValueError("oversized OOXML part")
        if item.filename.startswith("word/media/"):
            target = destination / "media" / name.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
            media.append({"archive_path": item.filename, "path": str(target), "size": item.file_size})
        elif item.filename.startswith("word/") and item.filename.endswith(".xml"):
            target = destination / "ooxml" / Path(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
            parts.append(item.filename)
    tree = ET.fromstring(archive.read("word/document.xml"))
    body = tree.find("w:body", ns)
    for index, element in enumerate(body, 1):
        kind = element.tag.rsplit("}", 1)[-1]
        if kind not in {"p", "tbl"}:
            continue
        text = "".join(element.itertext()) if False else "".join(node.text or "" for node in element.iter() if node.tag in {"{" + ns["w"] + "}t", "{" + ns["m"] + "}t"})
        style = element.find("w:pPr/w:pStyle", ns)
        equations = [ET.tostring(node, encoding="unicode") for node in element.findall(".//m:oMath", ns)]
        blocks.append({"id": f"block-{index}", "kind": kind, "style": style.get("{" + ns["w"] + "}val") if style is not None else None,
                       "text_preview_only": text, "omml": equations, "xml": ET.tostring(element, encoding="unicode")})
result = {"source": source.name, "note": "text_preview_only is not a substitute for OMML or visual formula verification; block numbers are not page numbers", "blocks": blocks, "media": media, "ooxml_parts": parts}
target = destination / "source_extract.json"
target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"path": str(target), "blocks": len(blocks), "formulas": sum(len(row["omml"]) for row in blocks), "media": len(media)}, ensure_ascii=False))
