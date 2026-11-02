"""Register completed Word deliveries without flattening their runnable websites.

The HTML-derived blocks are an index for the existing narration/video editor.
The original website and labs remain an immutable, separately served delivery.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any
from uuid import uuid4
from xml.etree import ElementTree

from .core import AppError


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _math_text(markup: str, fallback: str) -> str:
    """Keep fraction/power/root relationships in narration's plain-text view."""
    def render(node):
        tag = node.tag.rsplit("}", 1)[-1]
        children = [render(child) for child in node if child.tag.rsplit("}", 1)[-1] not in {"annotation", "annotation-xml"}]
        if tag == "mfrac" and len(children) == 2:
            return f"({children[0]})/({children[1]})"
        if tag in {"msup", "msub"} and len(children) == 2:
            return f"({children[0]}){'^' if tag == 'msup' else '_'}({children[1]})"
        if tag == "msubsup" and len(children) == 3:
            return f"({children[0]})_({children[1]})^({children[2]})"
        if tag == "msqrt":
            return "sqrt(" + " ".join(children) + ")"
        if tag == "mroot" and len(children) == 2:
            return f"root({children[0]}, {children[1]})"
        if tag in {"munder", "mover", "munderover"}:
            return tag + "(" + ", ".join(children) + ")"
        if tag in {"mtable", "mtr"}:
            return "[" + ("; " if tag == "mtable" else ", ").join(children) + "]"
        return " ".join(filter(None, [(node.text or "").strip(), *children]))
    try:
        return render(ElementTree.fromstring(markup)) or fallback
    except ElementTree.ParseError:
        # Preserve the exact structure if it cannot be expressed confidently.
        return markup or fallback


class _LessonHTML(HTMLParser):
    """Extract semantic content only; scripts, navigation and hidden UI are data."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.use_main = bool(re.search(r"<main(?:\s|>)", html, re.I))
        self.stack: list[dict[str, Any]] = []
        self.blocks: list[dict[str, Any]] = []
        self.captures: list[dict[str, Any]] = []
        self.feed(html)
        self.close()

    def _active(self) -> bool:
        return bool(self.stack and not any(row["skip"] for row in self.stack) and
                    any(row["tag"] == ("main" if self.use_main else "body") for row in self.stack))

    def handle_starttag(self, tag: str, attrs):
        attr = dict(attrs)
        style = attr.get("style", "").replace(" ", "").lower()
        self.stack.append({"tag": tag, "id": attr.get("id", ""),
                           "skip": tag in {"script", "style", "nav", "footer", "template", "noscript"} or
                           "hidden" in attr or attr.get("aria-hidden") == "true" or
                           "display:none" in style or "visibility:hidden" in style})
        if not self._active():
            return
        for capture in self.captures:
            if capture["tag"] == "math":
                capture["markup"].append(self.get_starttag_text())
            if capture["tag"] == "table" and tag in {"td", "th"}:
                capture["cell"] = []
            if tag == "br":
                capture["text"].append("\n")
        semantic = tag in {"h1", "h2", "h3", "h4", "p", "li", "pre", "textarea", "table", "math", "figcaption"}
        # Lists/tables can contain paragraphs; keep one table/list-item block.
        occupied = any(capture["tag"] in {"p", "li", "pre", "textarea", "table", "figcaption"}
                       for capture in self.captures)
        if semantic and (not occupied or tag == "math"):
            anchor = next((row["id"] for row in reversed(self.stack) if row["id"]), "")
            capture = {"tag": tag, "depth": len(self.stack), "anchor": anchor, "text": [],
                       "markup": [self.get_starttag_text()], "rows": [], "row": [], "cell": None,
                       "label": attr.get("aria-label", ""), "latex": ""}
            self.captures.append(capture)
            # Reserve order at start, so inline formulas stay after their containing paragraph.
            self.blocks.append(capture)
        if tag in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.stack.pop()

    def handle_startendtag(self, tag: str, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack and self.stack[-1]["tag"] == tag:
            self.handle_endtag(tag)

    def handle_data(self, value: str):
        if not self._active():
            return
        for capture in self.captures:
            capture["text"].append(value)
            if capture["tag"] == "table" and capture["cell"] is not None:
                capture["cell"].append(value)
            if capture["tag"] == "math":
                capture["markup"].append(escape(value))
                if any(row["tag"] == "annotation" for row in self.stack):
                    capture["latex"] += value

    def handle_endtag(self, tag: str):
        index = next((i for i in range(len(self.stack) - 1, -1, -1) if self.stack[i]["tag"] == tag), None)
        if index is None:
            return
        active = self._active()
        if active:
            for capture in self.captures:
                if capture["tag"] == "math":
                    capture["markup"].append(f"</{tag}>")
                if capture["tag"] == "table":
                    if tag in {"td", "th"} and capture["cell"] is not None:
                        capture["row"].append({"text": " ".join("".join(capture["cell"]).split())})
                        capture["cell"] = None
                    if tag == "tr" and capture["row"]:
                        capture["rows"].append(capture["row"])
                        capture["row"] = []
        self.captures[:] = [capture for capture in self.captures if capture["depth"] <= index]
        self.stack[index:] = []


def index_html(html: str, entry: str, context: dict[str, Any]):
    from .qmd import QmdBlock, QmdDocument

    if len(html.encode("utf-8")) > 16 * 1024 * 1024:
        raise AppError(422, "WORD_SITE_TOO_LARGE", "配套网页过大，无法建立讲解小节索引")
    parsed = _LessonHTML(html)
    blocks, anchors, ordinals = [], {}, {}
    for capture in parsed.blocks:
        text = " ".join("".join(capture["text"]).split())
        if not text:
            continue
        tag, anchor = capture["tag"], capture["anchor"]
        kind = ("heading" if tag.startswith("h") and tag[1:].isdigit() else
                "table" if tag == "table" else "formula" if tag == "math" else
                "pylab" if tag in {"pre", "textarea"} else "paragraph")
        key = f"{anchor}|{kind}"
        ordinal = ordinals.get(key, 0)
        ordinals[key] = ordinal + 1
        block_id = "word_" + hashlib.sha256(f"{entry}#{key}:{ordinal}".encode()).hexdigest()[:24]
        content: Any = text[:30000]
        if kind == "table":
            content = {"rows": capture["rows"], "text": text[:30000]}
        elif kind == "formula":
            markup = "".join(capture["markup"])
            content = {"text": capture["label"] or capture["latex"] or _math_text(markup, text),
                       "mathml": markup}
            if capture["latex"].strip():
                content["latex"] = capture["latex"].strip()
        elif kind == "pylab":
            # An index is never an alternative code execution path.
            content = {"code": "".join(capture["text"])[:30000], "language": "python", "text": "网页实验代码"}
        block = QmdBlock(block_id=block_id, block_type=kind, content=content,
                         source_anchor=[f"word:{entry}#{anchor or 'body'}"],
                         source_hash=_json_sha(content), origin="ai", runnable=False,
                         heading_level=int(tag[1]) if kind == "heading" else None)
        blocks.append(block)
        if kind == "heading" and anchor:
            anchors[block_id] = anchor
    if not blocks:
        raise AppError(422, "WORD_SITE_EMPTY", "生成网页没有可供讲解的正文，请先检查制作成果")
    if not any(block.block_type == "heading" for block in blocks):
        block_id = "word_" + hashlib.sha256((entry + "#body").encode()).hexdigest()[:24]
        blocks.insert(0, QmdBlock(block_id=block_id, block_type="heading", heading_level=2,
                                 content=context.get("chapter_title") or "教学资源",
                                 source_anchor=[f"word:{entry}#body"], origin="ai"))
    if len(blocks) > 5000:
        raise AppError(422, "WORD_SITE_TOO_LARGE", "生成网页的小节索引超过课程容量")
    qmd = QmdDocument(course_title=context.get("course_title", ""), chapter_title=context.get("chapter_title", ""),
                      audience=context.get("audience", ""), source_document_version=context["source_document_id"],
                      learning_objectives=context.get("learning_objectives", []), blocks=blocks)
    return qmd, anchors


def snapshot_root(storage_dir: str | Path, snapshot_id: str) -> Path:
    if not re.fullmatch(r"ws_[0-9a-f]{64}", str(snapshot_id)):
        raise AppError(404, "WORD_SITE_NOT_FOUND", "课程网页不存在")
    root = Path(storage_dir) / "word-course-snapshots" / snapshot_id
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise AppError(404, "WORD_SITE_NOT_FOUND", "课程网页不存在")
    return root


def resolve_snapshot_file(storage_dir: str | Path, snapshot_id: str, path: str) -> Path:
    from .word_authoring import _relative_file

    root = snapshot_root(storage_dir, snapshot_id)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        rows = manifest["files"]
        if "ws_" + _json_sha({"entry": manifest["entry"], "files": rows}) != snapshot_id:
            raise ValueError
        file = _relative_file(root / "files", path)
        relative = file.relative_to(root / "files").as_posix()
        expected = rows.get(relative)
        if not expected or not file.is_file() or file.stat().st_size != expected["bytes"] or _sha(file) != expected["sha256"]:
            raise ValueError
        return file
    except (OSError, ValueError, KeyError, TypeError):
        raise AppError(404, "WORD_SITE_NOT_FOUND", "课程网页资源不存在或内容已损坏") from None


def _snapshot(storage_dir: Path, output: Path, entry: str, source_hash: str) -> dict[str, Any]:
    from .word_authoring import _output_files

    if output.is_symlink() or getattr(output, "is_junction", lambda: False)():
        raise AppError(409, "WORD_DELIVERY_CHANGED", "制作成果目录不符合发布要求")
    files = _output_files(output, source_hash, include_metadata=True)
    if len(files) > 4096 or sum(file.stat().st_size for file in files) > 512 * 1024 * 1024:
        raise AppError(422, "WORD_DELIVERY_TOO_LARGE", "教学资源超过发布容量")
    rows = {file.relative_to(output).as_posix(): {"sha256": _sha(file), "bytes": file.stat().st_size} for file in files}
    if entry not in rows:
        raise AppError(409, "WORD_SITE_MISSING", "配套网页文件缺失，请检查制作成果")
    digest = _json_sha({"entry": entry, "files": rows})
    snapshot_id = "ws_" + digest
    root = snapshot_root(storage_dir, snapshot_id)
    if not root.exists():
        root.parent.mkdir(parents=True, exist_ok=True)
        staging = root.parent / (".build-" + uuid4().hex)
        try:
            for file in files:
                relative = file.relative_to(output).as_posix()
                target = staging / "files" / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, target)
                if _sha(target) != rows[relative]["sha256"]:
                    raise AppError(409, "WORD_DELIVERY_CHANGED", "制作成果正在变化，请等待任务结束后重试")
            (staging / "manifest.json").write_text(json.dumps({"entry": entry, "files": rows}, ensure_ascii=False), encoding="utf-8")
            try:
                os.replace(staging, root)
            except OSError:
                if not root.is_dir():
                    raise
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    # Validate even a pre-existing snapshot before registering it.
    for relative in rows:
        resolve_snapshot_file(storage_dir, snapshot_id, relative)
    return {"snapshotId": snapshot_id, "entry": entry, "sha256": digest}


def delivery_view(item: dict[str, Any]) -> dict[str, Any] | None:
    delivery = item.get("word_authoring_delivery") or {}
    site = delivery.get("word_site")
    return deepcopy(site) if isinstance(site, dict) else None


def _index_content(qmd) -> dict[str, Any]:
    """Ignore only bookkeeping rewritten by saving an attached video."""
    value = qmd.model_dump(mode="json")
    value.pop("generated_at", None)
    value["blocks"] = [block for block in value["blocks"] if block["block_type"] != "video"]
    for block in value["blocks"]:
        block.pop("origin", None)
    return value


def _continues_delivery(word_store, job: dict[str, Any], delivery_job: str, actor) -> bool:
    """A completed old branch must never replace a newer registered delivery."""
    current, seen = job, set()
    while len(seen) < 200:
        identifier = current.get("previous_job_id") or current.get("retry_job_id")
        if not identifier or identifier in seen:
            return False
        if identifier == delivery_job:
            return True
        seen.add(identifier)
        try:
            current = word_store.owned(identifier, actor)
        except AppError:
            return False
        if current.get("source_document_id") != job.get("source_document_id"):
            return False
    return False


def _preserved_videos(qmd_store, item, old_delivery, context):
    """Only explicit video additions may differ from the immutable Word index."""
    current = item.get("qmd")
    if current is None:
        return []
    site = old_delivery.get("word_site") or {}
    if not site.get("snapshotId") or not site.get("entry"):
        raise AppError(409, "WORD_COURSE_MANUAL_CHANGES", "当前课程没有可核对的原始网页索引，为保留教师修改，未覆盖课程")
    original = resolve_snapshot_file(qmd_store.storage_dir, site["snapshotId"], site["entry"])
    baseline, _ = index_html(original.read_text(encoding="utf-8-sig"), site["entry"], context)
    resources = deepcopy(item.get("resources"))
    if isinstance(resources, dict) and isinstance(resources.get("generation_evidence"), dict):
        resources["generation_evidence"].pop("teacher_changes", None)
    if (_index_content(current) != _index_content(baseline)
            or _json_sha(resources) != old_delivery.get("resources_sha256")):
        raise AppError(409, "WORD_COURSE_MANUAL_CHANGES", "当前课程正文或资源有教师修改，为保留这些内容，未覆盖课程；请先核对版本")
    return [block.model_copy(deep=True) for block in current.blocks if block.block_type == "video"]


def _restore_videos(qmd, videos, previous):
    """Keep attached media at its explicit section, never guess a new section."""
    from .narration_sections import section_blocks

    def semantic_content(rows, section_id):
        # Narration's text fingerprint intentionally omits runnable code and
        # some formula/table structure. A preserved video can demonstrate any
        # of these, so compare the complete teaching payload for its review.
        return [{key: block.get(key) for key in ("block_id", "block_type", "content", "heading_level", "component")}
                for block in section_blocks(rows, section_id) if block.get("block_type") != "video"]

    blocks = list(qmd.blocks)
    before = previous.model_dump(mode="json")["blocks"] if previous is not None else []
    after = qmd.model_dump(mode="json")["blocks"]
    pending = set()
    for video in videos:
        section_id = video.content.get("section_block_id") if isinstance(video.content, dict) else None
        start = next((index for index, block in enumerate(blocks)
                      if block.block_id == section_id and block.block_type == "heading"
                      and (block.heading_level or 2) <= 3), None)
        if start is None or any(block.block_id == video.block_id for block in blocks):
            raise AppError(409, "WORD_COURSE_VIDEO_SECTION_CHANGED",
                           "修订成果无法匹配已有视频的小节，原课程和视频已保留；请核对小节结构后再接入")
        if semantic_content(before, section_id) != semantic_content(after, section_id):
            video = video.model_copy(update={"needs_review": True})
        if video.needs_review:
            pending.add(section_id)
        level = blocks[start].heading_level or 2
        end = next((index for index in range(start + 1, len(blocks))
                    if blocks[index].block_type == "heading" and (blocks[index].heading_level or 2) <= level), len(blocks))
        blocks.insert(end, video)
    return qmd.model_copy(update={"blocks": blocks}), sorted(pending)


def prepare_course(qmd_store, word_store, job: dict[str, Any], actor) -> dict[str, Any]:
    from .qmd import _effective_source, _item_view
    from .word_authoring import _relative_file

    item = qmd_store.owned(job["source_document_id"], actor)
    if job.get("status") != "succeeded":
        raise AppError(409, "WORD_JOB_NOT_READY", "请等待教案制作和质量审核通过后，再进入讲解演示")
    workspace = word_store.workspace(job)
    try:
        context = json.loads((workspace / "input/context.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AppError(409, "WORD_CONTEXT_MISSING", "制作任务的章节确认记录缺失，无法接入课程") from None
    with qmd_store._lock:
        source = _effective_source(item)
        confirmation = item.get("confirmation")
        if (source.source_sha256 != job.get("source_sha256") or context.get("source_sha256") != source.source_sha256
                or context.get("source_document_id") != source.source_document_id or confirmation is None
                or context.get("confirmation") != confirmation.model_dump(mode="json")):
            raise AppError(409, "WORD_COURSE_CONTEXT_CHANGED", "教材或章节范围已修改，请返回课程编辑确认对应制作成果")
        old_delivery = item.get("word_authoring_delivery") or {}
        if old_delivery.get("job_id") == job["job_id"]:
            return _item_view(item)
        if item.get("head_revision_id") != job.get("input_revision_id"):
            raise AppError(409, "WORD_COURSE_REVISION_CONFLICT", "课程在制作期间已修改，请先保存并核对当前课程版本")
        if (old_delivery and job.get("requested_revision")
                and not _continues_delivery(word_store, job, old_delivery.get("job_id"), actor)):
            raise AppError(409, "WORD_COURSE_REVISION_CONFLICT", "该修订不基于当前课程成果，原课程已保留；请基于当前版本继续修订")
        videos = []
        if item.get("qmd") is not None:
            videos = _preserved_videos(qmd_store, item, old_delivery, context)
            if videos and not _continues_delivery(word_store, job, old_delivery.get("job_id"), actor):
                raise AppError(409, "WORD_COURSE_MANUAL_CHANGES", "请基于当前成果修订，原课程和已有视频已保留")
        declared = job.get("declared_artifacts") or []
        entry = next((str(row.get("path", "")).removeprefix("output/") for row in declared
                      if row.get("kind") == "site" and str(row.get("path", "")).lower().endswith((".html", ".htm"))), "")
        if not entry:
            entry = next((row.get("path", "") for row in job.get("artifacts", [])
                          if row.get("kind") == "site" and row.get("path", "").lower().endswith((".html", ".htm"))), "")
        output = workspace / "output"
        site_file = _relative_file(output, entry)
        if not site_file.is_file():
            raise AppError(409, "WORD_SITE_MISSING", "配套网页缺失，请检查制作成果")
        site = _snapshot(qmd_store.storage_dir, output, entry, source.source_sha256)
        frozen_site = resolve_snapshot_file(qmd_store.storage_dir, site["snapshotId"], entry)
        qmd, anchors = index_html(frozen_site.read_text(encoding="utf-8-sig"), entry, context)
        index_sha = _json_sha(qmd.model_dump(mode="json"))
        qmd, video_review_sections = _restore_videos(qmd, videos, item.get("qmd"))
        site["sectionAnchors"] = anchors
        resources = {"resources": [], "warnings": [], "generation_evidence": {
            "word_authoring_job_id": job["job_id"], "final_review_report": deepcopy(job.get("review") or {})}}
        if video_review_sections:
            note = "课件已修订，原有讲解视频已保留，请核对后发布"
            resources["warnings"].append(note)
            resources["generation_evidence"]["word_video_review"] = {
                "requires_review": True, "section_block_ids": video_review_sections, "message": note}
        from .document_repository import copy_record, adopt_record
        candidate = copy_record(item)
        candidate["revision_ids"] = list(item.get("revision_ids", []))
        candidate.update(qmd=qmd, resources=resources, state="resources_ready", dry_run=False,
                         word_authoring_delivery={"version": 1, "job_id": job["job_id"],
                           "source_sha256": source.source_sha256, "context_sha256": job.get("context_sha256"),
                           "word_site": site, "index_sha256": index_sha,
                           "resources_sha256": _json_sha(resources)})
        qmd_store.new_revision(candidate, "word_authoring_registered", item.get("head_revision_id"))
        adopt_record(item, candidate)
        return _item_view(item)
