"""Publish the saved teacher QMD snapshot to the optimized student client."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
import re
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, func, select

from .core import AppError, audit, begin_idempotency, finish_idempotency, get_db, require_roles
from .content_review import review_lesson
from .course_schema import PublishedLesson
from .lesson_context import prerequisite_blocks
from .models import (Classroom, ClassroomMember, PublishedAssessmentItem, PublishedCourse,
                     PublishedRelease, TenantMember, utcnow)
from .qmd import QmdDocument, _math_expression, _resource_text, _settings_store


router = APIRouter(tags=["课程发布"])


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    public: bool = False
    classroom_ids: list[str] = Field(default_factory=list, max_length=99)
    # 发布前检查项的可执行阻断（T6.2）：待复核 / 未过审必须被**逐项确认**才放行，
    # 而不是在界面上显示一句提示。确认会记入审计。
    acknowledged_review_items: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def has_audience(self):
        self.classroom_ids = list(dict.fromkeys(self.classroom_ids))
        if not self.public and not self.classroom_ids:
            raise ValueError("select at least one release audience")
        return self


def review_blockers(item: dict[str, Any]) -> list[dict[str, Any]]:
    """发布前必须被显式确认的阻断项（T6.2）。

    刻意**不是无解锁的硬阻断**：`teacher_changes.requires_review` 一旦置位就永远
    不会自动清除（教师编辑正文或资源都会置位），而编辑正是正常工作流。若发布被
    永久堵死，教师将无路可走。因此这里做成"默认拒绝 + 逐项确认后放行"，并把
    确认记入审计——它仍然是一道真门禁，而不是提示。
    """
    evidence = (item.get("resources") or {}).get("generation_evidence") or {}
    changes = evidence.get("teacher_changes") or {}
    verdict = (evidence.get("final_review_report") or {}).get("verdict")
    blockers: list[dict[str, Any]] = []
    if changes.get("requires_review"):
        touched = []
        if changes.get("qmd_changed"):
            touched.append("正文")
        count = len(changes.get("resource_ids") or [])
        if count:
            touched.append(f"{count} 项课程资源")
        blockers.append({"id": "teacher_changes", "label": "教师改动后尚未复核",
                         "detail": f"{'、'.join(touched)}被修改过，模型审核结论尚未覆盖这些改动"
                         if touched else "课程内容被修改过，模型审核结论尚未覆盖这些改动"})
    video_review = evidence.get("word_video_review") or {}
    if video_review.get("requires_review"):
        blockers.append({"id": "word_video_review", "label": "修订后的小节视频待核对",
                         "detail": video_review.get("message") or "课件已修订，原有讲解视频已保留，请核对后发布"})
    if "review_draft" in evidence:
        blockers.append({"id": "review_draft", "label": "载入的是未通过审核的草稿",
                         "detail": "该草稿的模型终审未通过，请按审核意见修订，或确认后带风险发布"})
    elif verdict in {"revise", "reject"}:
        blockers.append({"id": f"final_review_{verdict}", "label": "模型终审要求修订" if verdict == "revise" else "模型终审未通过",
                         "detail": "终审结论不是通过，请先按意见修订，或确认后带风险发布"})
    return blockers


def unacknowledged_blockers(item: dict[str, Any], acknowledged: list[str]) -> list[dict[str, Any]]:
    known = {str(value) for value in acknowledged}
    return [blocker for blocker in review_blockers(item) if blocker["id"] not in known]


def _identifier(value: str, prefix: str) -> str:
    value = re.sub(r"[^0-9A-Za-z_.-]+", "_", value).strip("_.-")
    if not value:
        value = hashlib.sha256(prefix.encode("utf-8")).hexdigest()[:16]
    if value[0].isdigit():
        value = prefix + "_" + value
    return value[:150]


def _content_text(value: Any) -> str:
    text = _resource_text(value).strip()
    if text:
        return text
    if isinstance(value, dict):
        rows = value.get("rows")
        if isinstance(rows, list):
            lines = []
            for row in rows:
                if isinstance(row, list):
                    cells = [str(cell.get("text", "")).strip() if isinstance(cell, dict) else str(cell).strip()
                             for cell in row]
                    if any(cells):
                        lines.append("｜".join(cells))
            return "\n".join(lines)
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, list):
        return "\n".join(filter(None, (_content_text(item) for item in value)))
    return str(value or "").strip()


def _formula(value: Any) -> str:
    if isinstance(value, dict):
        for name in ("latex", "formula", "text"):
            result = value.get(name)
            if isinstance(result, str) and result.strip():
                return result.strip()[:3000]
        native = value.get("native_math")
        if isinstance(native, list):
            # T1.3：LaTeX 是单一真源，逐条优先用它，而不是拿结构 s-expression 凑合。
            for item in native:
                if isinstance(item, dict):
                    latex = item.get("latex")
                    if isinstance(latex, str) and latex.strip():
                        return latex.strip()[:3000]
            # 兜底：条目本身没有 latex 时，才退回它的结构表达式。
            # 注意要传 structure 而不是整个条目——传条目只会得到 "()" 这种空壳。
            result = " ".join(filter(None, (_math_expression(item.get("structure"))
                                            for item in native if isinstance(item, dict)))).strip()
            if result:
                return result[:3000]
        structure = value.get("structure")
        result = _math_expression(structure)
        if result:
            return result[:3000]
    return (_content_text(value) or "公式")[:3000]


def _block_view(block, identifier: str, *, media_base: str = "") -> dict[str, Any] | None:
    kind = block.block_type
    text = _content_text(block.content)[:30000]
    if kind == "heading":
        return None
    if kind == "formula":
        return {"id": identifier, "type": "formula", "text": text,
                "formula": _formula(block.content)}
    if kind in {"callout", "term"}:
        return {"id": identifier, "type": "callout", "title": "术语" if kind == "term" else "提示",
                "text": text or "请结合教材上下文理解本段内容。"}
    if kind == "figure":
        return {"id": identifier, "type": "callout", "title": "教材图示",
                "text": text or "请结合原教材中的图示理解本节内容。"}
    if kind == "video":
        # 视频块（T6.5 / §11.1 A7）：此前没有这个分支，视频块会掉进下面的默认分支
        # 被**降级成纯文本**，地址直接丢失——两个渲染面自然都看不到视频。
        # 已发布课件的 schema 要求 video 必须带 url，所以无来源时映射成一条**可见**的
        # 说明（内容不丢、schema 仍合法），而不是假装没有这一块。
        payload = block.content if isinstance(block.content, dict) else {}
        url = str(payload.get("url") or "").strip()
        caption = str(payload.get("caption") or "").strip()
        # 平台自己生成的视频（T5.7）：块里存的是**媒体 digest**，学生侧地址在发布时才拼出来
        # （那时才有 course_id）。两处渲染面都靠这个字段拿到同源地址，不需要外部链接。
        digest = str(payload.get("media_digest") or "").strip()
        if not url and digest and media_base and len(digest) == 64:
            url = f"{media_base}{digest}"
        if url:
            return {"id": identifier, "type": "video", "url": url,
                    "text": caption or "教学视频"}
        return {"id": identifier, "type": "callout", "title": "视频缺少来源",
                "text": caption or "这一块声明了视频但没有提供地址。平台目前不生产视频，请补充外部地址。"}
    if kind in {"experiment", "pylab"}:
        return {"id": identifier, "type": "experiment",
                "title": "互动实验", "text": text or "本节包含互动实验。"}
    if kind == "quiz":
        return None
    return {"id": identifier, "type": "text", "text": text or "（本内容块需结合原教材查看。）"}


def _question_text(question: dict[str, Any]) -> str:
    text = str(question.get("question") or question.get("text") or "练习题").strip()
    options = question.get("options")
    if isinstance(options, list):
        rendered = []
        for index, option in enumerate(options):
            value = option.get("text", "") if isinstance(option, dict) else option
            rendered.append(f"{chr(65 + index)}. {value}")
        if rendered:
            text += "\n" + "\n".join(rendered)
    return text[:30000]


ASSESSMENT_ANSWER_FIELDS = ("correct_index", "answer_index", "answer", "correct_answer")
ASSESSMENT_QUESTION_TYPES = {"quiz", "assessment"}


def _resource_questions(resource: dict[str, Any]) -> list[Any]:
    questions = resource.get("questions")
    if not isinstance(questions, list):
        config = resource.get("config")
        questions = config.get("questions") if isinstance(config, dict) else []
    return questions if isinstance(questions, list) else []


def _assessment_options(question: dict[str, Any]) -> list[str] | None:
    raw = question.get("options")
    if not isinstance(raw, list) or len(raw) < 2:
        return None
    options = []
    for option in raw:
        value = option.get("text", "") if isinstance(option, dict) else option
        text = str(value or "").strip()
        if not text:
            return None
        options.append(text)
    return options


def _normalized_correct_index(question: dict[str, Any], options: list[str]) -> int | None:
    """Resolve only unambiguous single-choice answers; otherwise do not grade."""

    for key in ASSESSMENT_ANSWER_FIELDS:
        value = question.get(key)
        if value is None:
            continue
        count = len(options)
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if 0 <= value < count else None
        if not isinstance(value, str):
            return None
        value = value.strip()
        if len(value) == 1 and "A" <= value <= "Z":
            index = ord(value) - 65
            return index if index < count else None
        if value.isdigit():
            index = int(value)
            return index if index < count else None
        if value:
            matches = [index for index, option in enumerate(options) if option == value]
            if len(matches) == 1:
                return matches[0]
        return None
    return None


def _assessment_question_id(resource: dict[str, Any], resource_index: int,
                            question_index: int, question: dict[str, Any],
                            used: set[str]) -> str:
    explicit = question.get("id")
    if isinstance(explicit, str) and re.fullmatch(r"[\w.-]{1,120}", explicit) and explicit not in used:
        return explicit
    base = f"q-{resource.get('id') or resource_index}-{question_index + 1}"
    base = re.sub(r"[^\w.-]+", "-", base).strip(".-")[:120] or f"q-{resource_index + 1}-{question_index + 1}"
    candidate, suffix = base, 2
    while candidate in used:
        tail = f"-{suffix}"
        candidate = base[:120 - len(tail)] + tail
        suffix += 1
    return candidate


def _assessment_knowledge_point(question: dict[str, Any], section: dict[str, Any],
                                 lesson: dict[str, Any]) -> tuple[str, str]:
    for key in ("knowledge_point", "topic", "tag"):
        raw = question.get(key)
        if isinstance(raw, list):
            raw = "、".join(str(item).strip() for item in raw if str(item).strip())
        text = str(raw or "").strip()
        if text:
            return text[:200], "question"
    section_title = str(section.get("title") or "").strip()
    if section_title:
        return section_title[:200], "section"
    return str((lesson.get("course") or {}).get("title") or "").strip()[:200], "course"


def _assessment_resource_section(resource: dict[str, Any], sections: list[dict[str, Any]],
                                 interactive: dict[str, Any]) -> dict[str, Any]:
    """Resolve an authored section reference without trusting student input."""

    by_id = {str(section.get("id")): section for section in sections if section.get("id")}
    for key in ("section_id", "block_id"):
        value = resource.get(key)
        if isinstance(value, str) and value in by_id:
            return by_id[value]
    refs: list[str] = []
    candidates = [resource.get("source_block_id"), resource.get("block_id")]
    if isinstance(resource.get("source_block_ids"), list):
        candidates.extend(resource["source_block_ids"])
    for candidate in candidates:
        if isinstance(candidate, str) and candidate:
            refs.append(candidate)
    design = resource.get("design")
    if isinstance(design, dict):
        for candidate in design.get("source_block_ids", []) if isinstance(design.get("source_block_ids"), list) else []:
            if isinstance(candidate, str) and candidate:
                refs.append(candidate)
        if isinstance(design.get("source_block_id"), str) and design["source_block_id"]:
            refs.append(design["source_block_id"])
    block_section = {}
    for section in sections:
        section_id = str(section.get("id"))
        for block in section.get("blocks") or []:
            if isinstance(block, dict) and block.get("id"):
                block_section.setdefault(str(block["id"]), section_id)
    for ref in refs:
        if ref in block_section:
            return by_id[block_section[ref]]
    anchors = interactive.get("sectionAnchors") if isinstance(interactive.get("sectionAnchors"), dict) else {}
    for section in sections:
        if anchors.get(str(section.get("id"))) in refs:
            return section
    raw_blocks = interactive.get("blocks") if isinstance(interactive.get("blocks"), list) else []
    order = {str(block.get("block_id")): index for index, block in enumerate(raw_blocks)
             if isinstance(block, dict) and block.get("block_id")}
    positions = [order[ref] for ref in refs if ref in order]
    if positions:
        position = min(positions)
        selected = sections[0] if sections else {}
        for section in sections:
            anchor = anchors.get(str(section.get("id")))
            if anchor in order and order[anchor] <= position:
                selected = section
        return selected
    return sections[0] if sections else {}


def _extract_assessment_items(db, actor: Any, lesson: dict[str, Any]) -> None:
    """Persist normalized question-bank rows in the publication transaction."""

    tenant_id = actor.tenant_id
    course_id = lesson["course"]["id"]
    version = lesson["version"]
    db.execute(delete(PublishedAssessmentItem).where(
        PublishedAssessmentItem.tenant_id == tenant_id,
        PublishedAssessmentItem.course_id == course_id,
        PublishedAssessmentItem.version == version,
    ))
    sections = [section for section in lesson.get("sections") or [] if isinstance(section, dict) and section.get("id")]
    if not sections:
        return
    interactive = lesson.get("interactive") if isinstance(lesson.get("interactive"), dict) else {}
    resources = interactive.get("resources") if isinstance(interactive.get("resources"), list) else []
    used: set[str] = set()
    for resource_index, resource in enumerate(resources):
        if not isinstance(resource, dict) or resource.get("type") not in ASSESSMENT_QUESTION_TYPES:
            continue
        section = _assessment_resource_section(resource, sections, interactive)
        for question_index, question in enumerate(_resource_questions(resource)):
            if not isinstance(question, dict):
                continue
            options = _assessment_options(question)
            if options is None:
                continue
            correct_index = _normalized_correct_index(question, options)
            if correct_index is None:
                continue
            question_id = _assessment_question_id(resource, resource_index, question_index, question, used)
            used.add(question_id)
            knowledge_point, source = _assessment_knowledge_point(question, section, lesson)
            stem = str(question.get("question") or question.get("text") or "").strip()[:400]
            explanation = str(question.get("explanation") or question.get("analysis") or "").strip()
            db.add(PublishedAssessmentItem(
                tenant_id=tenant_id, course_id=course_id, version=version,
                question_id=question_id, section_id=str(section["id"]),
                resource_index=resource_index, question_index=question_index,
                knowledge_point=knowledge_point, knowledge_point_source=source,
                question_type="single_choice", stem_summary=stem,
                options_json=options, correct_index=correct_index, explanation=explanation,
            ))


def _resource_order(resource: dict[str, Any], positions: dict[str, int], fallback: int) -> tuple[int, int]:
    anchors = resource.get("source_block_ids") or resource.get("design", {}).get("source_block_ids") or []
    if not anchors and resource.get("source_block_id"):
        anchors = [resource["source_block_id"]]
    position = min((positions.get(anchor, 10**9) for anchor in anchors), default=10**9)
    return position, fallback


def _display_title(value: Any, *, fallback: str = "") -> str:
    """把"文件名式"标题整理成学生可读的课程标题（问题清单 UI-11）。

    典型脏数据：``第6章_时间序列预测_从历史规律到商业决策6.6``（上传时用文件名当章标题，
    下划线和小节号都被带进学生端）。只做展示层规范化，不改教师填写的正常标题。
    """
    text = str(value or "").strip()
    if not text:
        return fallback
    text = re.sub(r"[_]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    # 去掉结尾的小节号（6.6 / 6 / 第6节），但别把正常的年份、章节名切掉
    text = re.sub(r"[\s·—-]*\d+(?:\.\d+)*\s*$", "", text).strip(" ·—-")
    return text or fallback


def _sections(qmd: QmdDocument, resources: list[dict[str, Any]],
              *, media_base: str = "") -> tuple[list[dict[str, Any]], int, dict[str, str]]:
    positions = {block.block_id: index for index, block in enumerate(qmd.blocks)}
    section_rows: list[dict[str, Any]] = []
    current = {"anchor": "intro", "title": _display_title(qmd.chapter_title or qmd.course_title, fallback="课程正文"), "blocks": []}
    block_to_section: dict[str, dict[str, Any]] = {}
    used_blocks: set[str] = set()

    def unique_block_id(value: str) -> str:
        candidate = _identifier(value, "block")
        base = candidate
        suffix = 2
        while candidate in used_blocks:
            candidate = f"{base[:140]}_{suffix}"
            suffix += 1
        used_blocks.add(candidate)
        return candidate

    def finish():
        nonlocal current
        if current["blocks"]:
            section_rows.append(current)

    for block in qmd.blocks:
        if block.block_type == "heading":
            title = _content_text(block.content).strip() or "未命名小节"
            if current["blocks"]:
                finish()
                current = {"anchor": block.block_id, "title": title, "blocks": []}
            else:
                current["anchor"], current["title"] = block.block_id, title
            block_to_section[block.block_id] = current
            continue
        block_to_section[block.block_id] = current
        rendered = _block_view(block, unique_block_id(block.block_id), media_base=media_base)
        if rendered:
            current["blocks"].append(rendered)
    finish()

    experiments = [resource for resource in resources if resource.get("type") == "experiment"]
    for index, resource in enumerate(experiments):
        anchor = resource.get("source_block_id")
        target = block_to_section.get(anchor) or (section_rows[-1] if section_rows else None)
        if not target:
            continue
        description = str(resource.get("description") or resource.get("design", {}).get("learning_question") or
                          "调整参数，观察结果如何变化。")
        target["blocks"].append({
            "id": unique_block_id(str(resource.get("id") or f"experiment_{index + 1}")),
            "type": "experiment", "title": str(resource.get("title") or "互动实验")[:300],
            "text": description[:30000],
        })

    exercises: list[tuple[tuple[int, int], dict[str, Any]]] = []
    for index, resource in enumerate(resources):
        if resource.get("type") != "quiz":
            continue
        questions = resource.get("questions") or []
        for question_index, question in enumerate(questions):
            if isinstance(question, dict):
                exercises.append((_resource_order(resource, positions, index), {
                    "id": unique_block_id(f"{resource.get('id', 'quiz')}_{question_index + 1}"),
                    "type": "callout", "title": f"练习 {len(exercises) + 1}",
                    "text": _question_text(question),
                }))
    exercises.sort(key=lambda item: item[0])
    if exercises:
        section_rows.append({"anchor": "chapter_exercises", "title": "章末练习",
                             "blocks": [item[1] for item in exercises]})

    if not section_rows:
        section_rows = [{"anchor": "course_content", "title": _display_title(qmd.chapter_title, fallback="课程正文"),
                         "blocks": [{"id": unique_block_id("course_content"), "type": "text",
                                     "text": "课程内容已发布，请联系教师补充正文。"}]}]

    result: list[dict[str, Any]] = []
    section_anchors: dict[str, str] = {}
    for source_index, section in enumerate(section_rows, 1):
        chunks = [section["blocks"][offset:offset + 190]
                  for offset in range(0, len(section["blocks"]), 190)]
        for chunk_index, blocks in enumerate(chunks, 1):
            title = section["title"] + (f"（{chunk_index}）" if len(chunks) > 1 else "")
            number_match = re.match(r"^\s*((?:第?\d+章)|(?:\d+(?:\.\d+)*))", title)
            number = number_match.group(1) if number_match else str(len(result) + 1)
            characters = sum(len(block.get("text", "")) for block in blocks)
            section_id = _identifier(f"section_{section['anchor']}_{chunk_index}", "section")
            section_anchors[section_id] = section["anchor"]
            result.append({
                "id": section_id,
                "number": number[:40], "title": title[:300],
                "summary": title[:3000], "minutes": max(1, math.ceil(characters / 350)),
                "blocks": blocks,
            })
    if len(result) > 100:
        raise AppError(422, "COURSE_TOO_LARGE", "当前课程超过 100 个学生端章节，请缩小教材生成范围后发布。")
    return result, len(exercises), section_anchors


def _cover(qmd: QmdDocument) -> str:
    value = (qmd.course_title + " " + qmd.chapter_title).casefold()
    if "python" in value or "代码" in value or "编程" in value:
        return "python"
    if any(word in value for word in ("预测", "回归", "时间序列")):
        return "regression"
    return "statistics"


def _narration_manifest(item: dict[str, Any], qmd: QmdDocument) -> list[dict[str, Any]]:
    """只把教师已确认(ready)的讲解随课件发布；未确认的留在教师端。"""
    records = item.get("narrations") or []
    by_section = {record["section_block_id"]: record for record in records}
    manifest: list[dict[str, Any]] = []
    for block in qmd.blocks:
        if block.block_type != "heading":
            continue
        record = by_section.get(block.block_id)
        if not record or record.get("status") != "ready":
            continue
        scenes = []
        total = 0
        for scene in record.get("scenes", []):
            sentences = []
            for sentence in scene.get("sentences", []):
                if not sentence.get("audio_hash"):
                    continue
                total += int(sentence.get("duration_ms") or 0)
                sentences.append({"id": sentence["id"], "caption": sentence["caption"],
                                  "audio_hash": sentence["audio_hash"], "duration_ms": sentence["duration_ms"],
                                  "timing": sentence.get("timing") or [],
                                  "actions": sentence.get("actions", [])})
            if not sentences:
                continue
            scenes.append({"id": scene["id"], "title": scene["title"], "layout": scene["layout"],
                           "elements": scene.get("elements", []), "sentences": sentences,
                           "pause": scene.get("pause")})
        if scenes:
            manifest.append({"section_block_id": block.block_id, "section_title": record.get("section_title", ""),
                             "total_duration_ms": total, "scenes": scenes})
    return manifest


def _narration_records(request: Request, actor, source_id: str) -> list[dict[str, Any]]:
    """Read confirmed narrations from the narration store for publishing."""
    from .document_repository import narration_store_for
    store = narration_store_for(request.app)
    return [record for record in store.list_for(actor, source_id) if record.get("status") == "ready"]


def build_lesson(item: dict[str, Any], scenes: list[str], learners: int) -> dict[str, Any]:
    qmd: QmdDocument | None = item.get("qmd")
    if not qmd:
        raise AppError(409, "QMD_REQUIRED", "请先生成并保存 QMD，再发布到学生端。")
    resources = deepcopy((item.get("resources") or {}).get("resources", []))
    evidence = (item.get("resources") or {}).get("generation_evidence") or {}
    # 草稿是否存在要看**键是否出现**，不能看真值：空字典也会漏掉这个信号。
    review_required = bool("review_draft" in evidence or
                           (evidence.get("teacher_changes") or {}).get("requires_review") or
                           (evidence.get("word_video_review") or {}).get("requires_review") or
                           (evidence.get("final_review_report") or {}).get("verdict") in {"revise", "reject"})
    prerequisites = (item["preview_prerequisite_blocks"] if "preview_prerequisite_blocks" in item
                     else prerequisite_blocks(item))
    # course_id 要在 _sections 之前算出来：平台生成的视频块要在发布时拼出**学生侧**地址。
    course_id = _identifier(str(item["course_id"]), "course")
    sections, exercise_count, section_anchors = _sections(
        qmd, resources, media_base=f"/api/v1/courses/{course_id}/media/")
    narrations = _narration_manifest(item, qmd)
    experiment_resource = next((resource for resource in resources if resource.get("type") == "experiment"), {})
    params = experiment_resource.get("params") if isinstance(experiment_resource.get("params"), dict) else {}
    values = params.get("points") if isinstance(params, dict) else None
    points = []
    if isinstance(values, list):
        for pair in values[:2000]:
            if isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(value, (int, float)) for value in pair):
                points.append([float(pair[0]), float(pair[1])])
    if not points:
        points = [[0.0, 0.0], [1.0, 1.0]]
    lesson = {
        "course": {
            "id": course_id, "subject": _display_title(qmd.course_title, fallback="互动教材")[:300],
            "title": _display_title(qmd.chapter_title or qmd.course_title, fallback=item["source"].filename)[:300],
            "subtitle": qmd.audience[:300], "teacher": "", "category": "互动教材",
            "level": (qmd.audience or "通用")[:120], "cover": _cover(qmd),
            "duration": sum(section["minutes"] for section in sections),
            "points": exercise_count, "learners": learners,
            "description": ("；".join(qmd.learning_objectives) or "由教师从教材制作并发布的互动课程。")[:10000],
            "goals": [goal[:300] for goal in qmd.learning_objectives[:100]],
            "scenes": scenes, "sceneLabels": {}, "download": False, "revision": "pending",
        },
        "sections": sections, "version": "pending",
        "source": {"title": item["source"].filename[:300], "page": 0},
        "experiment": {
            "id": _identifier(str(experiment_resource.get("id") or "course_experiment"), "experiment"),
            "title": str(experiment_resource.get("title") or "课程互动实验")[:300],
            "points": points,
            "datasetId": _identifier(str(params.get("datasetId") or "course_dataset"), "dataset"),
            "template": json.dumps(params, ensure_ascii=False, separators=(",", ":"))[:30000],
        },
        "interactive": {
            "chapterTitle": qmd.chapter_title,
            "courseTitle": qmd.course_title,
            "sourceDocumentId": item["source"].source_document_id,
            "blocks": qmd.model_dump(mode="json")["blocks"],
            "prerequisiteBlocks": [block.model_dump(mode="json") if hasattr(block, "model_dump") else block
                                   for block in prerequisites],
            "resources": resources,
            "learningObjectives": qmd.learning_objectives,
            "reviewRequired": review_required,
            "sectionAnchors": section_anchors,
            "narrations": narrations,
        },
    }
    from .word_course_bridge import delivery_view
    word_site = delivery_view(item)
    if word_site:
        lesson["interactive"]["wordSite"] = word_site
    canonical = deepcopy(lesson)
    canonical["course"].pop("revision", None)
    canonical.pop("version", None)
    version = _lesson_version(lesson)
    lesson["course"]["revision"] = lesson["version"] = version
    return lesson


def _lesson_version(lesson: dict[str, Any], salt: str = "") -> str:
    """版本号 = 规范化内容的哈希（salt 为空时，与既有版本号完全一致）。

    回滚必须用 salt 生成**新的**版本号：`published_release` 的 (课程, 版本) 唯一约束
    与学生进度按版本隔离，都要求版本号单调、退役版本不复活（T6.3）。
    """
    canonical = deepcopy(lesson)
    canonical["course"].pop("revision", None)
    canonical.pop("version", None)
    payload = json.dumps(canonical, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")) + salt
    return "pub_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _archive_release(db, actor: Any, lesson: dict[str, Any], evidence: dict[str, Any],
                     restored_from: str | None) -> PublishedRelease | None:
    """把这一版写进发布历史（T6.3）。同一版本只归档一次。"""
    existing = db.scalar(select(PublishedRelease.id).where(
        PublishedRelease.tenant_id == actor.tenant_id,
        PublishedRelease.course_id == lesson["course"]["id"],
        PublishedRelease.version == lesson["version"]))
    if existing:
        return None
    release = PublishedRelease(tenant_id=actor.tenant_id, course_id=lesson["course"]["id"],
                               version=lesson["version"], teacher_member_id=actor.id,
                               lesson_json=deepcopy(lesson), evidence_json=evidence,
                               restored_from=restored_from)
    db.add(release)
    return release


def _import_lesson(db, actor, document, *, evidence: dict[str, Any] | None = None,
                   restored_from: str | None = None):
    try:
        lesson = PublishedLesson.model_validate(document).model_dump(mode="json", exclude_none=True)
    except ValidationError as error:
        raise AppError(422, "INVALID_LESSON", "课件格式不符合学生端协议。",
                       {"errors": [item["type"] for item in error.errors()[:20]]}) from None
    labels = {}
    for scene in lesson["course"]["scenes"]:
        if scene == "gongkai":
            labels[scene] = "公开课程"
            continue
        classroom = db.scalar(select(Classroom).where(
            Classroom.id == scene.removeprefix("banji:"), Classroom.tenant_id == actor.tenant_id,
            Classroom.teacher_member_id == actor.id, Classroom.status == "active",
        ))
        if not classroom:
            raise AppError(422, "INVALID_CLASSROOM", "发布班级不存在、已停用或不属于当前教师。")
        labels[scene] = classroom.name
    lesson["course"]["teacher"] = actor.display_name
    lesson["course"]["sceneLabels"] = labels
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.course_id == lesson["course"]["id"],
    ).with_for_update())
    if course:
        if course.teacher_member_id != actor.id:
            raise AppError(409, "COURSE_OWNER_CONFLICT", "不能覆盖其他教师的课程。")
        if course.version == lesson["version"] and course.lesson_json != lesson:
            raise AppError(409, "IMMUTABLE_VERSION", "课程内容变化时必须生成新的发布版本。")
        if course.version != lesson["version"] and lesson["version"] in course.used_versions_json:
            raise AppError(409, "REUSED_VERSION", "历史发布版本不能重新使用。")
    else:
        course = PublishedCourse(tenant_id=actor.tenant_id, teacher_member_id=actor.id,
                                 course_id=lesson["course"]["id"], used_versions_json=[])
        db.add(course)
    course.used_versions_json = sorted(set(course.used_versions_json) | {lesson["version"]})
    course.version, course.lesson_json = lesson["version"], lesson
    course.status, course.updated_at = "published", utcnow()
    db.flush()
    _extract_assessment_items(db, actor, lesson)
    _archive_release(db, actor, lesson, evidence or {}, restored_from)
    return course


def _publication_view(course: PublishedCourse) -> dict[str, Any]:
    lesson = course.lesson_json
    scene = lesson["course"]["scenes"][0]
    # 撤回后不再提供学生端地址：该地址只对当前可访问的发布版本有意义，
    # 否则教师拿到的是一个点开即 404 的链接，状态与链接语义矛盾。
    student_url = None
    if course.status == "published":
        student_url = f"/student/kecheng/{course.course_id}?scene={scene}&version={course.version}"
    return {
        "course_id": course.course_id, "version": course.version, "status": course.status,
        "interactive_ready": bool(lesson.get("interactive")),
        "narration_sections": [item["section_title"] for item in
                               (lesson.get("interactive") or {}).get("narrations", [])],
        "title": lesson["course"]["title"], "subject": lesson["course"]["subject"],
        "scenes": lesson["course"]["scenes"], "scene_labels": lesson["course"]["sceneLabels"],
        "sections": len(lesson["sections"]), "updated_at": course.updated_at.isoformat(),
        "student_url": student_url,
    }


@router.post("/source-documents/{source_id}/publish")
def publish(source_id: str, body: PublishRequest, request: Request, db=Depends(get_db),
            actor=Depends(require_roles("teacher"))):
    item = _settings_store(request).owned(source_id, actor)

    # 发布前检查项的可执行阻断（T6.2）：默认拒绝，逐项确认后才放行。
    unacknowledged = unacknowledged_blockers(item, body.acknowledged_review_items)
    if unacknowledged:
        raise AppError(409, "REVIEW_REQUIRED",
                       "发布前还有未复核的检查项，请先处理，或逐项确认后带风险发布",
                       {"blockers": unacknowledged})
    # 已确认的讲解随课件一起发布；未确认的留在教师端工作室。
    # 确认后又改过正文的讲解（stale）不能发布：音频说的是旧内容，学生听到的会跟页面对不上。
    from .narration import _section_entries
    entries = {entry["section_block_id"]: entry for entry in _section_entries(item)}
    _records = _narration_records(request, actor, source_id)
    item["narrations"] = [
        record for record in _records
        if (entries.get(record.get("section_block_id")) or {}).get("fingerprint") == record.get("content_fingerprint")
    ]
    scenes = (["gongkai"] if body.public else []) + [f"banji:{identifier}" for identifier in body.classroom_ids]
    learners = 0
    if body.classroom_ids:
        learners = int(db.scalar(select(func.count()).select_from(ClassroomMember).where(
            ClassroomMember.tenant_id == actor.tenant_id,
            ClassroomMember.classroom_id.in_(body.classroom_ids),
            ClassroomMember.status == "active",
        )) or 0)
    payload = {**body.model_dump(), "head_revision_id": item.get("head_revision_id")}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    lesson = build_lesson(item, scenes, learners)
    # 内容快检只对"公开发布"生效：按班级发布仍在教师与本人学生的既有授权范围内，
    # 公开课程则会进入所有已登录学生可见的课程广场。
    review: dict[str, Any] = {"configured": False, "passed": True, "findings": [], "applied": False}
    if body.public:
        report = review_lesson(lesson, rules_path=getattr(
            request.app.state.settings, "content_review_rules_path", None))
        review = {**report, "applied": True}
        if not report["passed"]:
            raise AppError(422, "CONTENT_REVIEW_FAILED",
                           "公开发布前的内容快检未通过，请修改后重试",
                           {"findings": report["findings"][:10],
                            "configured": report["configured"]})
    course = _import_lesson(db, actor, lesson, evidence={
        "review_blockers": [blocker["id"] for blocker in review_blockers(item)],
        "acknowledged_review_items": sorted({str(value) for value in body.acknowledged_review_items}),
        "content_review": {"applied": review["applied"], "configured": review["configured"],
                           "passed": review["passed"], "findings": len(review["findings"])}})
    audit(db, actor, "course.published", "published_course", course.id,
          {"version": course.version, "source_document_id": source_id, "scenes": scenes,
           "acknowledged_review_items": sorted({str(value) for value in body.acknowledged_review_items}),
           "content_review": {"applied": review["applied"], "configured": review["configured"],
                              "passed": review["passed"], "findings": len(review["findings"])}})
    result = _publication_view(course)
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result


@router.get("/source-documents/{source_id}/publication")
def source_publication(source_id: str, request: Request, db=Depends(get_db),
                       actor=Depends(require_roles("teacher"))):
    item = _settings_store(request).owned(source_id, actor)
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.course_id == _identifier(str(item["course_id"]), "course"),
    ))
    return {"publication": _publication_view(course) if course else None,
            # 尚未发布时也要能看到阻断项，否则教师在点发布前根本不知道有门槛（T6.2）。
            "review_blockers": review_blockers(item)}


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=160)


@router.get("/source-documents/{source_id}/publication/versions")
def publication_versions(source_id: str, request: Request, db=Depends(get_db),
                         actor=Depends(require_roles("teacher"))):
    """发布历史（T6.3）：只返回可核对的摘要，不回传整份课件正文。"""
    item = _settings_store(request).owned(source_id, actor)
    course_id = _identifier(str(item["course_id"]), "course")
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.course_id == course_id))
    rows = db.scalars(select(PublishedRelease).where(
        PublishedRelease.tenant_id == actor.tenant_id,
        PublishedRelease.course_id == course_id,
    ).order_by(PublishedRelease.created_at.desc())).all()
    return {
        "current_version": course.version if course else None,
        "status": course.status if course else None,
        "items": [{"version": row.version, "created_at": row.created_at.isoformat(),
                   "restored_from": row.restored_from,
                   "title": (row.lesson_json.get("course") or {}).get("title"),
                   "sections": len(row.lesson_json.get("sections") or []),
                   "current": bool(course and row.version == course.version)} for row in rows],
    }


@router.post("/source-documents/{source_id}/publication/rollback")
def rollback_publication(source_id: str, body: RollbackRequest, request: Request,
                         db=Depends(get_db), actor=Depends(require_roles("teacher"))):
    """回到历史发布版本（T6.3）。

    回滚**不是**复活旧版本号：`published_release` 的 (课程, 版本) 唯一约束与学生进度
    按版本隔离，都要求版本号单调。因此回滚产出**一个新版本**，内容等于被选中的历史
    版本，并用 `restored_from` 记住它来自哪里——历史依旧可追溯，也不会把学生在该
    旧版本上的阅读进度重新翻出来。
    """
    item = _settings_store(request).owned(source_id, actor)
    course_id = _identifier(str(item["course_id"]), "course")
    release = db.scalar(select(PublishedRelease).where(
        PublishedRelease.tenant_id == actor.tenant_id,
        PublishedRelease.course_id == course_id,
        PublishedRelease.version == body.version))
    if release is None:
        raise AppError(404, "RELEASE_NOT_FOUND", "找不到该历史发布版本")
    current = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.course_id == course_id).with_for_update())
    if current is None:
        raise AppError(404, "PUBLICATION_NOT_FOUND", "该课程还没有发布版本")
    if current.teacher_member_id != actor.id:
        raise AppError(409, "COURSE_OWNER_CONFLICT", "不能覆盖其他教师的课程。")
    if current.version == body.version:
        raise AppError(409, "ALREADY_CURRENT", "该版本就是当前发布版本，无需回滚")

    lesson = deepcopy(release.lesson_json)
    lesson["course"]["revision"] = lesson["version"] = _lesson_version(
        lesson, salt=f"#rollback:{body.version}:{utcnow().isoformat()}")
    course = _import_lesson(db, actor, lesson,
                            evidence={"rolled_back_from": body.version,
                                      "rolled_back_from_created_at": release.created_at.isoformat()},
                            restored_from=body.version)
    audit(db, actor, "course.rolled_back", "published_course", course.id,
          {"from_version": body.version, "version": course.version})
    db.commit()
    return _publication_view(course)


@router.get("/teacher/published-courses")
def teacher_courses(request: Request, db=Depends(get_db), actor=Depends(require_roles("teacher"))):
    deleted_ids = {item["course_id"] for item in _settings_store(request).list_owned(actor, deleted=True)}
    courses = db.scalars(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
    ).order_by(PublishedCourse.updated_at.desc()))
    return {"items": [_publication_view(course) for course in courses if course.course_id not in deleted_ids]}


@router.post("/teacher/published-courses/{course_id}/withdraw")
def withdraw(course_id: str, request: Request, db=Depends(get_db),
             actor=Depends(require_roles("teacher"))):
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.course_id == course_id,
    ).with_for_update())
    if not course:
        raise AppError(404, "COURSE_NOT_FOUND", "已发布课程不存在。")
    payload = {"course_id": course_id, "version": course.version}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    course.status, course.updated_at = "withdrawn", utcnow()
    audit(db, actor, "course.withdrawn", "published_course", course.id, {"version": course.version})
    result = _publication_view(course)
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result
