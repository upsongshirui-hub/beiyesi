"""Site-wide persisted likes, bookmarks, and comments for approved public student works."""
from __future__ import annotations

from datetime import timedelta
import re
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import portal_sessions, student_works as sw, work_bundles as bundles
from .core import AppError, get_db
from .models import (
    AuthThrottle,
    StudentWorkComment,
    StudentWorkReaction,
    TenantMember,
    utcnow,
)
from .security import digest

router = APIRouter()

VISITOR_COOKIE = "bayes_gallery_vid"
VISITOR_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
MAX_SOCIAL_BODY = 16 * 1024
RATE_WINDOW = timedelta(minutes=10)
REACTION_LIMIT = 60
COMMENT_LIMIT = 15
DUPLICATE_WINDOW = timedelta(seconds=60)
MAX_COMMENTS = 100


class ReactionPayload(sw.CleanModel):
    kind: Literal["like", "save"]


class CommentPayload(sw.CleanModel):
    content: str = Field(min_length=1, max_length=300)
    author_name: str = Field(default="", max_length=20)


async def _read_payload(request: Request, model):
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise AppError(415, "JSON_REQUIRED", "请以 JSON 格式提交")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_SOCIAL_BODY:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "请求内容过长")
        body.extend(chunk)
    try:
        return model.model_validate_json(bytes(body))
    except (ValidationError, ValueError):
        raise AppError(422, "INVALID_SOCIAL_INPUT", "提交内容不符合要求，请检查后再试") from None


async def reaction_body(request: Request) -> ReactionPayload:
    return await _read_payload(request, ReactionPayload)


async def comment_body(request: Request) -> CommentPayload:
    return await _read_payload(request, CommentPayload)


def _optional_member(request: Request, db) -> TenantMember | None:
    """Resolve active portal member if signed in, without failing for public visitors."""
    settings = request.app.state.settings
    candidates: list[TenantMember] = []
    for role in ("admin", "teacher", "student"):
        name = portal_sessions.cookie_name(settings, role)
        sess = portal_sessions._lookup(db, settings, request.cookies.get(name, ""), role)
        if sess:
            m = db.scalar(
                select(TenantMember).where(
                    TenantMember.id == sess.member_id,
                    TenantMember.tenant_id == settings.tenant_id,
                )
            )
            if m and m.status == "active" and m.user.status == "active" and not m.user.must_set_password:
                candidates.append(m)
    if not candidates and settings.session_cookie in request.cookies:
        sess = portal_sessions._lookup(db, settings, request.cookies.get(settings.session_cookie, ""))
        if sess:
            m = db.scalar(
                select(TenantMember).where(
                    TenantMember.id == sess.member_id,
                    TenantMember.tenant_id == settings.tenant_id,
                )
            )
            if m and m.status == "active" and m.user.status == "active" and not m.user.must_set_password:
                candidates.append(m)
    return candidates[0] if candidates else None


def _privacy_name(member: TenantMember) -> str:
    prefix = sw.surname(member.display_name)
    if member.role in ("teacher", "admin"):
        return f"{prefix or '任课'}老师"
    return f"{prefix or '某'}同学"


def _resolve_actor(request: Request, db, *, create_visitor: bool = False):
    tenant_id = request.app.state.settings.tenant_id
    member = _optional_member(request, db)
    raw = request.headers.get("X-Gallery-Visitor", "").strip()
    if not VISITOR_PATTERN.fullmatch(raw):
        cookie_raw = request.cookies.get(VISITOR_COOKIE, "").strip()
        raw = cookie_raw if VISITOR_PATTERN.fullmatch(cookie_raw) else ""
    new_cookie = None
    if not raw and create_visitor:
        raw = secrets.token_urlsafe(24)
        new_cookie = raw
    vhash = digest(f"work-visitor:{tenant_id}:{raw}")[:48] if raw else ""
    actor_key = f"member:{member.id}" if member else (f"visitor:{vhash}" if vhash else "")
    return member, vhash, actor_key, new_cookie


def _set_visitor_cookie(request: Request, response: JSONResponse, raw_token: str | None):
    if not raw_token:
        return response
    settings = request.app.state.settings
    response.set_cookie(
        VISITOR_COOKIE,
        raw_token,
        max_age=365 * 24 * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return response


def _client_hash(request: Request, tenant_id: str) -> str:
    host = request.client.host if request.client else "unknown"
    return digest(f"work-social-client:{tenant_id}:{host}")


def _enforce_rate(db, request: Request, tenant_id: str, scope: str, limit: int, now) -> str:
    client_hash = _client_hash(request, tenant_id)
    key = digest(f"{scope}:{tenant_id}:{client_hash}")
    dialect = db.bind.dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(AuthThrottle).values(key=key, attempts=0, window_started_at=now).on_conflict_do_nothing())
    bucket = db.scalar(select(AuthThrottle).where(AuthThrottle.key == key).with_for_update())
    if now - bucket.window_started_at >= RATE_WINDOW:
        bucket.attempts = 0
        bucket.window_started_at = now
    if bucket.attempts >= limit:
        seconds = max(1, int((bucket.window_started_at + RATE_WINDOW - now).total_seconds()) + 1)
        raise AppError(429, "SOCIAL_RATE_LIMITED", f"操作太频繁，请 {seconds} 秒后再试", {"retry_after": seconds})
    bucket.attempts += 1
    return client_hash


def social_counts_map(db, tenant_id: str, work_ids: list[str]) -> dict[str, dict[str, int]]:
    """Batch aggregate likes, saves, and visible comments per public work ID."""
    ids = list({wid for wid in work_ids if wid})
    if not ids:
        return {}
    out = {wid: {"likes": 0, "saves": 0, "comments": 0} for wid in ids}
    reaction_rows = db.execute(
        select(StudentWorkReaction.work_id, StudentWorkReaction.kind, func.count())
        .where(StudentWorkReaction.tenant_id == tenant_id, StudentWorkReaction.work_id.in_(ids))
        .group_by(StudentWorkReaction.work_id, StudentWorkReaction.kind)
    ).all()
    for work_id, kind, count in reaction_rows:
        if work_id in out:
            if kind == "like":
                out[work_id]["likes"] = int(count)
            elif kind == "save":
                out[work_id]["saves"] = int(count)
    comment_rows = db.execute(
        select(StudentWorkComment.work_id, func.count())
        .where(
            StudentWorkComment.tenant_id == tenant_id,
            StudentWorkComment.work_id.in_(ids),
            StudentWorkComment.status == "visible",
        )
        .group_by(StudentWorkComment.work_id)
    ).all()
    for work_id, count in comment_rows:
        if work_id in out:
            out[work_id]["comments"] = int(count)
    return out


def _work_social_state(db, tenant_id: str, work_id: str, actor_key: str) -> dict:
    counts = social_counts_map(db, tenant_id, [work_id]).get(work_id, {"likes": 0, "saves": 0, "comments": 0})
    liked = False
    saved = False
    if actor_key:
        kinds = set(
            db.scalars(
                select(StudentWorkReaction.kind).where(
                    StudentWorkReaction.tenant_id == tenant_id,
                    StudentWorkReaction.work_id == work_id,
                    StudentWorkReaction.actor_key == actor_key,
                )
            ).all()
        )
        liked = "like" in kinds
        saved = "save" in kinds
    return {
        "work_id": work_id,
        "like_count": counts["likes"],
        "save_count": counts["saves"],
        "comment_count": counts["comments"],
        "liked": liked,
        "saved": saved,
    }


def _comment_item(row: StudentWorkComment, member: TenantMember | None, vhash: str) -> dict:
    can_moderate = bool(member and member.role in ("teacher", "admin"))
    is_owner = bool(
        (member and row.author_member_id and row.author_member_id == member.id)
        or (vhash and row.visitor_key and row.visitor_key == vhash)
    )
    return {
        "id": row.id,
        "author_name": row.author_name,
        "author_role": row.author_role,
        "content": row.content,
        "created_at": row.created_at.isoformat(),
        "can_delete": can_moderate or is_owner,
    }


@router.get("/public/gallery/{work_id}/social")
def get_work_social(work_id: str, request: Request, db=Depends(get_db)):
    w, _ = bundles.get_public(db, request, work_id)
    tenant_id = request.app.state.settings.tenant_id
    member, vhash, actor_key, new_cookie = _resolve_actor(request, db, create_visitor=True)
    state = _work_social_state(db, tenant_id, w.id, actor_key)
    rows = list(
        db.scalars(
            select(StudentWorkComment)
            .where(
                StudentWorkComment.tenant_id == tenant_id,
                StudentWorkComment.work_id == w.id,
                StudentWorkComment.status == "visible",
            )
            .order_by(StudentWorkComment.created_at.desc(), StudentWorkComment.id.desc())
            .limit(MAX_COMMENTS)
        )
    )
    viewer = {
        "authenticated": member is not None,
        "display_name": _privacy_name(member) if member else "",
        "role": member.role if member else "visitor",
        "can_moderate": bool(member and member.role in ("teacher", "admin")),
    }
    payload = {
        **state,
        "viewer": viewer,
        "comments": [_comment_item(row, member, vhash) for row in rows],
    }
    return _set_visitor_cookie(request, JSONResponse(payload), new_cookie)


@router.post("/public/gallery/{work_id}/reactions")
def toggle_work_reaction(
    work_id: str,
    request: Request,
    payload: ReactionPayload = Depends(reaction_body),
    db=Depends(get_db),
):
    w, _ = bundles.get_public(db, request, work_id)
    tenant_id = request.app.state.settings.tenant_id
    now = utcnow()
    _enforce_rate(db, request, tenant_id, "work-reaction-rate", REACTION_LIMIT, now)
    member, _, actor_key, new_cookie = _resolve_actor(request, db, create_visitor=True)

    existing = db.scalar(
        select(StudentWorkReaction).where(
            StudentWorkReaction.tenant_id == tenant_id,
            StudentWorkReaction.work_id == w.id,
            StudentWorkReaction.kind == payload.kind,
            StudentWorkReaction.actor_key == actor_key,
        )
    )
    if existing:
        db.delete(existing)
        db.commit()
    else:
        row = StudentWorkReaction(
            tenant_id=tenant_id,
            work_id=w.id,
            kind=payload.kind,
            actor_key=actor_key,
            member_id=member.id if member else None,
            created_at=now,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    state = _work_social_state(db, tenant_id, w.id, actor_key)
    return _set_visitor_cookie(request, JSONResponse(state), new_cookie)


@router.post("/public/gallery/{work_id}/comments")
def create_work_comment(
    work_id: str,
    request: Request,
    payload: CommentPayload = Depends(comment_body),
    db=Depends(get_db),
):
    w, _ = bundles.get_public(db, request, work_id)
    tenant_id = request.app.state.settings.tenant_id
    now = utcnow()
    client_hash = _enforce_rate(db, request, tenant_id, "work-comment-rate", COMMENT_LIMIT, now)
    member, vhash, _, new_cookie = _resolve_actor(request, db, create_visitor=True)

    duplicate = db.scalar(
        select(StudentWorkComment.id).where(
            StudentWorkComment.tenant_id == tenant_id,
            StudentWorkComment.work_id == w.id,
            StudentWorkComment.client_hash == client_hash,
            StudentWorkComment.content == payload.content,
            StudentWorkComment.status == "visible",
            StudentWorkComment.created_at >= now - DUPLICATE_WINDOW,
        )
    )
    if duplicate:
        raise AppError(409, "DUPLICATE_COMMENT", "这条评论刚刚已经发表过了")

    custom_name = " ".join(payload.author_name.split())[:20]
    if member:
        author_role = member.role if member.role in ("student", "teacher", "admin") else "visitor"
        author_name = custom_name or _privacy_name(member)
    else:
        author_role = "visitor"
        author_name = custom_name or "访客"

    row = StudentWorkComment(
        tenant_id=tenant_id,
        work_id=w.id,
        author_name=author_name,
        author_role=author_role,
        author_member_id=member.id if member else None,
        visitor_key=vhash,
        client_hash=client_hash,
        content=payload.content,
        status="visible",
        created_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    total = db.scalar(
        select(func.count()).where(
            StudentWorkComment.tenant_id == tenant_id,
            StudentWorkComment.work_id == w.id,
            StudentWorkComment.status == "visible",
        )
    ) or 0
    return _set_visitor_cookie(
        request,
        JSONResponse({"comment": _comment_item(row, member, vhash), "comment_count": int(total)}, status_code=201),
        new_cookie,
    )


@router.delete("/public/gallery/{work_id}/comments/{comment_id}")
def delete_work_comment(work_id: str, comment_id: str, request: Request, db=Depends(get_db)):
    w, _ = bundles.get_public(db, request, work_id)
    tenant_id = request.app.state.settings.tenant_id
    member, vhash, _, _ = _resolve_actor(request, db, create_visitor=False)

    row = db.scalar(
        select(StudentWorkComment).where(
            StudentWorkComment.id == comment_id,
            StudentWorkComment.tenant_id == tenant_id,
            StudentWorkComment.work_id == w.id,
            StudentWorkComment.status == "visible",
        )
    )
    if not row:
        raise AppError(404, "COMMENT_NOT_FOUND", "没有找到这条评论")

    can_moderate = bool(member and member.role in ("teacher", "admin"))
    is_owner = bool(
        (member and row.author_member_id and row.author_member_id == member.id)
        or (vhash and row.visitor_key and row.visitor_key == vhash)
    )
    if not (can_moderate or is_owner):
        raise AppError(403, "COMMENT_DELETE_FORBIDDEN", "只能删除自己发表的评论，或由任课教师管理")

    row.status = "hidden"
    row.deleted_at = utcnow()
    db.commit()

    total = db.scalar(
        select(func.count()).where(
            StudentWorkComment.tenant_id == tenant_id,
            StudentWorkComment.work_id == w.id,
            StudentWorkComment.status == "visible",
        )
    ) or 0
    return {"deleted": True, "comment_count": int(total)}
