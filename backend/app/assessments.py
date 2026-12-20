"""Server-graded single-choice assessment submissions and per-student replay state."""

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .core import AppError, begin_idempotency, finish_idempotency, get_db, require_roles
from .courses import authorized_course
from .models import AssessmentSubmission, PublishedAssessmentItem, TenantMember


router = APIRouter(tags=["学生自测"])


class AssessmentSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=160)
    question_id: str = Field(min_length=1, max_length=160)
    selected_index: StrictInt
    client_event_id: str = Field(min_length=8, max_length=128)


def _result(record: AssessmentSubmission, item: PublishedAssessmentItem) -> dict:
    return {
        "question_id": record.question_id,
        "section_id": record.section_id,
        "knowledge_point": record.knowledge_point,
        "attempt_no": record.attempt_no,
        "selected_index": record.selected_index,
        "is_correct": record.is_correct,
        "explanation": item.explanation if item is not None else "",
        "submitted_at": record.created_at.isoformat(),
    }


@router.post("/courses/{course_id}/assessments/submissions")
def submit_assessment(course_id: str, scene: str, body: AssessmentSubmissionRequest,
                      request: Request, db=Depends(get_db),
                      actor=Depends(require_roles("student"))):
    if scene == "teacher-preview":
        raise AppError(404, "COURSE_UNAVAILABLE", "课件未发布、已撤回或不属于当前班级。")
    course = authorized_course(db, actor, course_id, scene, body.version)
    item = db.scalar(select(PublishedAssessmentItem).where(
        PublishedAssessmentItem.tenant_id == actor.tenant_id,
        PublishedAssessmentItem.course_id == course.course_id,
        PublishedAssessmentItem.version == course.version,
        PublishedAssessmentItem.question_id == body.question_id,
    ))
    if item is None:
        raise AppError(422, "INVALID_QUESTION", "题目不属于当前课程版本。")
    if not 0 <= body.selected_index < len(item.options_json or []):
        raise AppError(422, "INVALID_OPTION", "所选选项不在本题范围内。")
    payload = {**body.model_dump(), "scene": scene}
    scope = (
        AssessmentSubmission.tenant_id == actor.tenant_id,
        AssessmentSubmission.member_id == actor.id,
        AssessmentSubmission.course_id == course.course_id,
        AssessmentSubmission.scene == scene,
        AssessmentSubmission.version == course.version,
    )
    for _ in range(3):
        previous = begin_idempotency(db, request, actor, payload)
        if previous is not None:
            return previous
        try:
            existing = db.scalar(select(AssessmentSubmission).where(
                *scope, AssessmentSubmission.client_event_id == body.client_event_id,
            ))
            if existing is not None:
                if (existing.question_id != body.question_id
                        or existing.selected_index != body.selected_index):
                    raise AppError(409, "IDEMPOTENCY_CONFLICT", "同一作答事件不能用于不同答案。")
                result = _result(existing, item)
                finish_idempotency(db, request, actor, payload, result)
                db.commit()
                return result
            db.scalar(select(TenantMember).where(TenantMember.id == actor.id).with_for_update())
            latest_attempt = db.scalar(select(func.max(AssessmentSubmission.attempt_no)).where(
                *scope, AssessmentSubmission.question_id == body.question_id,
            )) or 0
            record = AssessmentSubmission(
                tenant_id=actor.tenant_id, member_id=actor.id, course_id=course.course_id,
                scene=scene, version=course.version, section_id=item.section_id,
                question_id=item.question_id, knowledge_point=item.knowledge_point,
                attempt_no=latest_attempt + 1, selected_index=body.selected_index,
                is_correct=body.selected_index == item.correct_index,
                graded_by="server", client_event_id=body.client_event_id,
            )
            with db.begin_nested():
                db.add(record)
                db.flush()
            result = _result(record, item)
            finish_idempotency(db, request, actor, payload, result)
            db.commit()
            return result
        except IntegrityError:
            db.rollback()
            continue
    raise AppError(409, "ASSESSMENT_BUSY", "作答正在提交，请稍后重试。")


@router.get("/courses/{course_id}/assessments/me")
def my_assessments(course_id: str, scene: str, version: str | None = None,
                   db=Depends(get_db), actor=Depends(require_roles("student"))):
    course = authorized_course(db, actor, course_id, scene, version)
    items = list(db.scalars(select(PublishedAssessmentItem).where(
        PublishedAssessmentItem.tenant_id == actor.tenant_id,
        PublishedAssessmentItem.course_id == course.course_id,
        PublishedAssessmentItem.version == course.version,
    )))
    items_by_id = {item.question_id: item for item in items}
    records = list(db.scalars(select(AssessmentSubmission).where(
        AssessmentSubmission.tenant_id == actor.tenant_id,
        AssessmentSubmission.member_id == actor.id,
        AssessmentSubmission.course_id == course.course_id,
        AssessmentSubmission.scene == scene,
        AssessmentSubmission.version == course.version,
    ).order_by(AssessmentSubmission.attempt_no, AssessmentSubmission.created_at,
               AssessmentSubmission.id)))
    grouped: dict[str, list[AssessmentSubmission]] = {}
    for record in records:
        grouped.setdefault(record.question_id, []).append(record)
    order = {item.question_id: (item.resource_index, item.question_index) for item in items}
    rows = []
    for question_id, attempts in grouped.items():
        attempts.sort(key=lambda record: (record.attempt_no, record.created_at, record.id))
        first, latest = attempts[0], attempts[-1]
        item = items_by_id.get(question_id)
        rows.append({
            "question_id": question_id,
            "section_id": latest.section_id,
            "knowledge_point": latest.knowledge_point,
            "first_is_correct": first.is_correct,
            "latest_selected_index": latest.selected_index,
            "latest_is_correct": latest.is_correct,
            "attempt_count": len(attempts),
            "explanation": item.explanation if item is not None else "",
            "_order": order.get(question_id, (10**9, 10**9)),
        })
    rows.sort(key=lambda row: (row["_order"], row["question_id"]))
    for row in rows:
        row.pop("_order", None)
    return {"version": course.version, "items": rows}
