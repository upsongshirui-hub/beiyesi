"""Export acceptance chapters with the current renderer and optionally serve locally."""
from __future__ import annotations

import argparse
from copy import deepcopy
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.lesson_export import export_html
from app.qmd import DirectoryConfirmation, QmdDocument, SourceDocument


def read_saved_item(path: Path):
    """Export a snapshot without QmdStore's interrupted-job recovery writes."""
    item = json.loads(path.read_text(encoding="utf-8"))
    item["source"] = SourceDocument.model_validate(item["source"])
    for key in ("qmd", "confirmed_qmd"):
        if item.get(key):
            item[key] = QmdDocument.model_validate(item[key])
    if item.get("confirmation"):
        item["confirmation"] = DirectoryConfirmation.model_validate(item["confirmation"])
    return item


def select_sections(item, sections: list[str]):
    """Select numbered section subtrees in source order, retaining their resources."""
    if not sections or any(not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", section) for section in sections):
        raise ValueError("Sections must be numbered identifiers such as 6.1 6.2")
    wanted = set(sections)
    found, blocks, active_level = set(), [], None
    titles = []
    qmd = item["qmd"]
    for block in qmd.blocks:
        if block.block_type == "heading":
            level = block.heading_level or 1
            if active_level is not None and level <= active_level:
                active_level = None
            text = block.content if isinstance(block.content, str) else ""
            match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)+)(?=\s|[^0-9.]|$)", text)
            if match and match.group(1) in wanted:
                found.add(match.group(1))
                titles.append(text)
                active_level = level if active_level is None else min(active_level, level)
        if active_level is not None:
            blocks.append(block)
    if found != wanted:
        raise ValueError("Requested sections not found: " + ", ".join(sorted(wanted - found)))
    ids = {block.block_id for block in blocks}
    selected = deepcopy(item)
    selected["qmd"] = qmd.model_copy(update={"blocks": deepcopy(blocks)})
    first_selected = next(index for index, block in enumerate(qmd.blocks) if block.block_id in ids)
    selected["preview_prerequisite_blocks"] = [deepcopy(block) for block in qmd.blocks[:first_selected]
                                               if isinstance(block.content, dict)
                                               and block.content.get("language") == "python"
                                               and block.content.get("code_role") == "source"]
    resources = (item.get("resources") or {}).get("resources", [])
    selected["resources"] = {"resources": [deepcopy(resource) for resource in resources
                                          if resource.get("source_block_id") in ids],
                             "warnings": list((item.get("resources") or {}).get("warnings", []))}
    return selected, titles


def run(output: Path, port: int | None, *, chapters=None, sections=None, export_dir=None):
    output = output.resolve()
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    destination = export_dir.resolve() if export_dir else output
    destination.mkdir(parents=True, exist_ok=True)
    pages = {}
    manifest = {"source_directory": str(output), "network_requests": 0,
                "new_model_generation": False, "previews": []}
    samples = [sample for sample in report["samples"] if not chapters or sample["chapter"] in chapters]
    if not samples or chapters and set(chapters) != {sample["chapter"] for sample in samples}:
        raise ValueError("Requested chapter is missing from the acceptance report")
    if sections and len(samples) != 1:
        raise ValueError("Section previews require exactly one chapter")
    for sample in samples:
        chapter = sample["chapter"]
        item = read_saved_item(output / "materials" / f"{sample['source_document_id']}.json")
        titles = []
        if sections:
            item, titles = select_sections(item, sections)
        suffix = "-sections-" + "-".join(sections) if sections else ""
        path = destination / f"chapter-{chapter}{suffix}-preview.html"
        content = export_html(item)
        if sections:
            # Insert after rendering, so the controlled renderer cannot erase
            # the scope/provenance notice and no textbook HTML is trusted.
            notice = ("范围预览：" + "；".join(titles) +
                      "。复用已保存的教材与资源，本次没有重新调用模型。习题统一位于全部正文末尾。")
            banner = '<aside class="scope-preview-notice" role="note" style="padding:12px 20px;background:#e8efe9;color:#224a38">' + escape(notice) + '</aside>'
            content = content.replace('</script></body>', '</script>' + banner + '</body>')
        path.write_text(content, encoding="utf-8")
        pages[f"/chapter{chapter}"] = path
        resources = (item.get("resources") or {}).get("resources", [])
        quizzes = [resource for resource in resources if resource.get("type") in {"quiz", "assessment"}]
        manifest["previews"].append({"chapter": chapter, "sections": titles, "html": path.name,
                                     "source_document_id": sample["source_document_id"],
                                     "source_revision_id": item.get("head_revision_id"),
                                     "blocks": len(item["qmd"].blocks), "resources": len(resources),
                                     "prerequisite_source_block_ids": [block.block_id for block in item.get("preview_prerequisite_blocks", [])],
                                     "quiz_groups": len(quizzes),
                                     "questions": sum(len(resource.get("questions", [])) for resource in quizzes)})
        print(str(path), flush=True)
    if sections or export_dir:
        (destination / "preview-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if port is None:
        return

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            page = pages.get(self.path.split("?", 1)[0].rstrip("/"))
            if page is None:
                self.send_error(404)
                return
            data = page.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    for route in pages:
        print(f"Preview: http://127.0.0.1:{port}{route}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/qmd-interactive-acceptance")
    parser.add_argument("--port", type=int)
    parser.add_argument("--chapter", type=int, nargs="+", help="Export only these chapters")
    parser.add_argument("--sections", nargs="+", help="Numbered section subtrees, for example 6.1 6.2")
    parser.add_argument("--export-dir", type=Path, help="Write previews separately from acceptance records")
    args = parser.parse_args()
    run(args.output, args.port, chapters=args.chapter, sections=args.sections, export_dir=args.export_dir)
