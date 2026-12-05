"""Anonymous website responses and administrator-only processing.

The selected role is descriptive only. It never authenticates a visitor or
grants access to any response. No supplier/model call is made here.
"""
from datetime import date, datetime, time, timedelta, timezone
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .core import AppError, audit, get_db, require_roles
from .models import AuthThrottle, SiteFeedback, SiteFeedbackReceipt, Tenant, utcnow
from .security import digest

router = APIRouter()
MAX_BODY = 16 * 1024
WINDOW = timedelta(minutes=10)
LIMIT = 5
FeedbackStatus = Literal['new', 'in_progress', 'resolved', 'archived']
FeedbackKind = Literal['feedback', 'survey']


class CleanModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    @field_validator('*', mode='before')
    @classmethod
    def no_control_characters(cls, value):
        if isinstance(value, str) and any(ord(c) < 32 and c not in '\n\r\t' for c in value):
            raise ValueError('Control character')
        return value


class FeedbackAnswers(CleanModel):
    kind: Literal['problem', 'idea', 'like']
    area: Literal['homepage', 'course', 'video', 'learning', 'other']
    role: Literal['visitor', 'teacher', 'student', 'other']
    message: str = Field(min_length=1, max_length=2000)
    contact: str = Field(default='', max_length=120)


class SurveyAnswers(CleanModel):
    needs: list[Literal['course', 'lab', 'video', 'learning']] = Field(default_factory=list, max_length=4)
    rating: Literal['1', '2', '3', '4', '5']
    wish: str = Field(default='', max_length=1000)

    @field_validator('needs')
    @classmethod
    def normalize_needs(cls, value):
        return sorted(set(value))


class Submission(CleanModel):
    kind: FeedbackKind
    language: Literal['zh-CN', 'en'] = 'zh-CN'
    answers: FeedbackAnswers | SurveyAnswers

    @model_validator(mode='after')
    def matching_answers(self):
        if (self.kind == 'feedback') != isinstance(self.answers, FeedbackAnswers):
            raise ValueError('Answers must match response kind')
        return self


class FeedbackUpdate(CleanModel):
    status: FeedbackStatus
    internal_note: str = Field(default='', max_length=2000)
    revision: int = Field(ge=1, strict=True)


async def read_submission(request: Request) -> Submission:
    # Parse after bounded streaming, rather than FastAPI's unbounded JSON body
    # parsing. This also handles chunked requests without Content-Length.
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise AppError(415, 'JSON_REQUIRED', '请以 JSON 格式提交反馈')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise AppError(413, 'FEEDBACK_TOO_LARGE', '反馈内容过长，请精简后再提交')
        body.extend(chunk)
    try:
        return Submission.model_validate_json(bytes(body))
    except (ValidationError, ValueError):
        raise AppError(422, 'INVALID_FEEDBACK', '反馈字段不符合要求，请检查后再提交') from None


def public_result(row):
    return {'id': row.id, 'created_at': row.created_at.isoformat()}


def detail(row):
    return {'id': row.id, 'kind': row.kind, 'language': row.language,
            'answers': row.answers_json, 'status': row.status,
            'internal_note': row.internal_note, 'revision': row.revision,
            'created_at': row.created_at.isoformat(), 'updated_at': row.updated_at.isoformat()}


def receipt_result(db, tenant_id, key_hash, payload_hash):
    receipt = db.get(SiteFeedbackReceipt, (tenant_id, key_hash))
    if not receipt:
        return None
    if receipt.payload_hash != payload_hash:
        raise AppError(409, 'IDEMPOTENCY_CONFLICT', '本次提交标识已用于其他内容，请重新提交')
    row = db.scalar(select(SiteFeedback).where(SiteFeedback.id == receipt.feedback_id,
                                             SiteFeedback.tenant_id == tenant_id))
    if row is None:
        raise AppError(409, 'FEEDBACK_UNAVAILABLE', '反馈记录暂不可读取，请稍后重试')
    return public_result(row)


def lock_bucket(db, tenant_id, client_hash, now):
    key = digest('site-feedback-rate:' + tenant_id + ':' + client_hash)
    dialect = db.bind.dialect.name
    if dialect == 'postgresql':
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(AuthThrottle).values(key=key, attempts=0, window_started_at=now).on_conflict_do_nothing())
    bucket = db.scalar(select(AuthThrottle).where(AuthThrottle.key == key).with_for_update())
    if now - bucket.window_started_at >= WINDOW:
        bucket.attempts = 0
        bucket.window_started_at = now
    return bucket


@router.post('/public/feedback')
def submit_feedback(request: Request, payload: Submission = Depends(read_submission), db=Depends(get_db)):
    tenant_id = request.app.state.settings.tenant_id
    if not db.scalar(select(Tenant.id).where(Tenant.id == tenant_id, Tenant.status == 'active')):
        raise AppError(503, 'FEEDBACK_UNAVAILABLE', '平台尚未准备好接收反馈，请稍后重试')
    try:
        key = str(UUID(request.headers.get('Idempotency-Key', '')))
    except ValueError:
        raise AppError(400, 'IDEMPOTENCY_KEY_REQUIRED', '请提供有效的提交标识') from None
    key_hash = digest(key)
    data = payload.model_dump(mode='json')
    payload_hash = digest(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
    existing = receipt_result(db, tenant_id, key_hash, payload_hash)
    if existing:
        return JSONResponse(existing)
    now = utcnow()
    # ASGI client is set by the server's trusted-proxy policy. Never trust an
    # arbitrary X-Forwarded-For header here. Keep no original IP or user agent.
    client_hash = digest('site-feedback-client:' + tenant_id + ':' + (request.client.host if request.client else 'unknown'))
    bucket = lock_bucket(db, tenant_id, client_hash, now)
    # A PostgreSQL request may have waited for another writer's bucket lock.
    existing = receipt_result(db, tenant_id, key_hash, payload_hash)
    if existing:
        return JSONResponse(existing)
    if bucket.attempts >= LIMIT:
        seconds = max(1, int((bucket.window_started_at + WINDOW - now).total_seconds()) + 1)
        return JSONResponse({'code': 'FEEDBACK_RATE_LIMITED', 'message': '提交较频繁，请稍后重试',
                             'request_id': request.state.request_id, 'details': None},
                            status_code=429, headers={'Retry-After': str(seconds)})
    bucket.attempts += 1
    row = db.scalar(select(SiteFeedback).where(
        SiteFeedback.tenant_id == tenant_id, SiteFeedback.client_hash == client_hash,
        SiteFeedback.fingerprint == payload_hash, SiteFeedback.created_at >= now - WINDOW,
    ).order_by(SiteFeedback.created_at.desc()).limit(1))
    created = row is None
    if row is None:
        row = SiteFeedback(tenant_id=tenant_id, kind=payload.kind, language=payload.language,
                           answers_json=data['answers'], client_hash=client_hash,
                           fingerprint=payload_hash, created_at=now, updated_at=now)
        db.add(row)
        db.flush()
    db.add(SiteFeedbackReceipt(tenant_id=tenant_id, key_hash=key_hash,
                              payload_hash=payload_hash, feedback_id=row.id, created_at=now))
    try:
        db.commit()
    except IntegrityError:
        # Same key from two distinct client buckets: the unique receipt wins,
        # and rolling back discards this transaction's extra response as well.
        db.rollback()
        existing = receipt_result(db, tenant_id, key_hash, payload_hash)
        if existing:
            return JSONResponse(existing)
        raise AppError(409, 'FEEDBACK_RETRY', '提交发生冲突，请稍后重试') from None
    return JSONResponse(public_result(row), status_code=201 if created else 200)


@router.get('/admin/feedback')
def list_feedback(kind: FeedbackKind | None = None, status: FeedbackStatus | None = None,
                  since: date | None = None, until: date | None = None,
                  offset: int = Query(default=0, ge=0, le=100000),
                  limit: int = Query(default=20, ge=1, le=100),
                  member=Depends(require_roles('admin')), db=Depends(get_db)):
    if since and until and since > until:
        raise AppError(422, 'INVALID_DATE_RANGE', '起始日期不能晚于结束日期')
    criteria = [SiteFeedback.tenant_id == member.tenant_id]
    if kind:
        criteria.append(SiteFeedback.kind == kind)
    if status:
        criteria.append(SiteFeedback.status == status)
    if since:
        criteria.append(SiteFeedback.created_at >= datetime.combine(since, time.min, timezone.utc))
    if until:
        # Avoid overflow when a valid ISO date is 9999-12-31.
        criteria.append(SiteFeedback.created_at <= datetime.combine(until, time.max, timezone.utc))
    rows = db.scalars(select(SiteFeedback).where(*criteria).order_by(
        SiteFeedback.created_at.desc(), SiteFeedback.id.desc()).offset(offset).limit(limit))
    items = []
    for row in rows:
        summary = row.answers_json.get('message') if row.kind == 'feedback' else row.answers_json.get('wish')
        items.append({'id': row.id, 'kind': row.kind, 'status': row.status,
                      'created_at': row.created_at.isoformat(), 'summary': (summary or '一分钟问卷')[:140]})
    return {'items': items,
            'total': db.scalar(select(func.count()).select_from(SiteFeedback).where(*criteria)),
            'pending_count': db.scalar(select(func.count()).select_from(SiteFeedback).where(
                SiteFeedback.tenant_id == member.tenant_id, SiteFeedback.status == 'new'))}


def get_feedback(db, tenant_id, feedback_id):
    row = db.scalar(select(SiteFeedback).where(SiteFeedback.id == feedback_id, SiteFeedback.tenant_id == tenant_id))
    if not row:
        raise AppError(404, 'FEEDBACK_NOT_FOUND', '反馈不存在或无权查看')
    return row


@router.get('/admin/feedback/{feedback_id}')
def feedback_detail(feedback_id: str, member=Depends(require_roles('admin')), db=Depends(get_db)):
    return detail(get_feedback(db, member.tenant_id, feedback_id))


@router.put('/admin/feedback/{feedback_id}')
def process_feedback(feedback_id: str, payload: FeedbackUpdate,
                     member=Depends(require_roles('admin')), db=Depends(get_db)):
    row = get_feedback(db, member.tenant_id, feedback_id)
    previous_status = row.status
    result = db.execute(update(SiteFeedback).where(
        SiteFeedback.id == feedback_id, SiteFeedback.tenant_id == member.tenant_id,
        SiteFeedback.revision == payload.revision,
    ).values(status=payload.status, internal_note=payload.internal_note,
             revision=payload.revision + 1, updated_at=utcnow(), updated_by=member.id),
        execution_options={'synchronize_session': False})
    if result.rowcount != 1:
        raise AppError(409, 'FEEDBACK_CHANGED', '反馈已被其他管理员更新，请重新读取后处理')
    audit(db, member, 'site_feedback.updated', 'site_feedback', feedback_id,
          {'previous_status': previous_status, 'status': payload.status,
           'revision': payload.revision + 1})
    db.commit()
    db.refresh(row)
    return detail(row)
