"""Extract source evidence without executing document code or losing OMML."""
import json
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZipFile
import xml.etree.ElementTree as ET

source, destination = map(Path, sys.argv[1:3])
destination.mkdir(parents=True, exist_ok=True)
ns = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "v": "urn:schemas-microsoft-com:vml",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
}
blocks, media, parts = [], [], []
media_by_rel_target = {}
rel_map = {}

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
            row = {"archive_path": item.filename, "filename": name.name, "path": str(target), "size": item.file_size}
            media.append(row)
            media_by_rel_target["media/" + name.name] = row
            media_by_rel_target["/word/media/" + name.name] = row
        elif item.filename.startswith("word/") and (item.filename.endswith(".xml") or item.filename.endswith(".rels")):
            target = destination / "ooxml" / Path(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(item))
            parts.append(item.filename)

    if "word/_rels/document.xml.rels" in archive.namelist():
        rels_tree = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
        for rel in rels_tree:
            rid = rel.attrib.get("Id")
            tgt = rel.attrib.get("Target", "")
            if rid and "image" in rel.attrib.get("Type", "").lower():
                rel_map[rid] = tgt.lstrip("./")

    tree = ET.fromstring(archive.read("word/document.xml"))
    body = tree.find("w:body", ns)
    raw_texts = []
    for index, element in enumerate(body, 1):
        kind = element.tag.rsplit("}", 1)[-1]
        if kind not in {"p", "tbl"}:
            continue
        text = "".join(node.text or "" for node in element.iter() if node.tag in {"{" + ns["w"] + "}t", "{" + ns["m"] + "}t"})
        style = element.find("w:pPr/w:pStyle", ns)
        equations = [ET.tostring(node, encoding="unicode") for node in element.findall(".//m:oMath", ns)]
        img_refs = []
        seen_rids = set()
        for blip in element.findall(".//a:blip", ns):
            rid = blip.attrib.get("{" + ns["r"] + "}embed") or blip.attrib.get("{" + ns["r"] + "}link")
            if rid and rid not in seen_rids:
                seen_rids.add(rid)
                tgt = rel_map.get(rid)
                m = media_by_rel_target.get(tgt) or media_by_rel_target.get("media/" + PurePosixPath(tgt).name if tgt else "")
                if m:
                    img_refs.append({"rid": rid, "filename": m["filename"], "path": m["path"], "size": m["size"]})
        for vimg in element.findall(".//v:imagedata", ns):
            rid = vimg.attrib.get("{" + ns["r"] + "}id")
            if rid and rid not in seen_rids:
                seen_rids.add(rid)
                tgt = rel_map.get(rid)
                m = media_by_rel_target.get(tgt) or media_by_rel_target.get("media/" + PurePosixPath(tgt).name if tgt else "")
                if m:
                    img_refs.append({"rid": rid, "filename": m["filename"], "path": m["path"], "size": m["size"]})
        doc_descs = [pr.attrib.get("descr") or pr.attrib.get("title") or "" for pr in element.findall(".//wp:docPr", ns)]
        for i, ref in enumerate(img_refs):
            if i < len(doc_descs) and doc_descs[i]:
                ref["alt"] = doc_descs[i][:200]
        block = {
            "id": f"block-{index}",
            "kind": kind,
            "style": style.get("{" + ns["w"] + "}val") if style is not None else None,
            "text_preview_only": text,
            "omml": equations,
            "images": img_refs,
            "xml": ET.tostring(element, encoding="unicode"),
        }
        blocks.append(block)
        raw_texts.append((block["id"], text.strip()))

image_map = []
for pos_idx, block in enumerate(blocks):
    if not block["images"]:
        continue
    prev_ctx = ""
    for k in range(pos_idx - 1, max(-1, pos_idx - 4), -1):
        if raw_texts[k][1]:
            prev_ctx = raw_texts[k][1][:120]
            break
    next_ctx = ""
    for k in range(pos_idx + 1, min(len(blocks), pos_idx + 4)):
        if raw_texts[k][1]:
            next_ctx = raw_texts[k][1][:120]
            break
    for ref in block["images"]:
        image_map.append({
            "block_id": block["id"],
            "rid": ref["rid"],
            "filename": ref["filename"],
            "path": ref["path"],
            "size": ref["size"],
            "alt": ref.get("alt", ""),
            "context_before": prev_ctx,
            "context_after": next_ctx,
        })

result = {
    "source": source.name,
    "note": "text_preview_only is not a substitute for OMML or visual formula verification; block numbers are not page numbers",
    "blocks": blocks,
    "media": media,
    "image_map": image_map,
    "ooxml_parts": parts,
}
target = destination / "source_extract.json"
target.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
summary_images = [
    {
        "block_id": row["block_id"],
        "filename": row["filename"],
        "path": row["path"],
        "context_before": row["context_before"][:60],
        "context_after": row["context_after"][:60],
    }
    for row in image_map[:40]
]
print(json.dumps({
    "path": str(target),
    "blocks": len(blocks),
    "formulas": sum(len(row["omml"]) for row in blocks),
    "media": len(media),
    "image_map": summary_images,
}, ensure_ascii=False))
