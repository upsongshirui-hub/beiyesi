"""Short lived, session-bound access to immutable runnable Word course assets."""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import secrets
from threading import RLock
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request

from .core import AppError, get_db, require_roles
from .models import AuthSession, TenantMember, utcnow
from .qmd import _settings_store
from .security import digest
from .word_course_bridge import delivery_view, resolve_snapshot_file

router = APIRouter(tags=["Word 课程网页"])
_LOCK = RLock()


def _grants(request):
    if not hasattr(request.app.state, "word_course_grants"):
        request.app.state.word_course_grants = {}
    return request.app.state.word_course_grants


def _issue(request, actor, site, *, source_id, course=None, scene=""):
    session = request.state.auth_session
    now = utcnow()
    identity = (session.id, source_id, site["snapshotId"],
                course.course_id if course else "", course.version if course else "", scene)
    with _LOCK:
        grants = _grants(request)
        for key in list(grants):
            if grants[key]["expires"] <= now:
                del grants[key]
        existing = next((row for row in grants.values() if row["identity"] == identity), None)
        if existing:
            token = existing["token"]
        else:
            if len(grants) >= 5000:
                del grants[min(grants, key=lambda key: grants[key]["expires"])]
            token = secrets.token_urlsafe(32)
            grants[digest(token)] = {
                "token": token, "identity": identity, "session_id": session.id,
                "tenant_id": actor.tenant_id, "member_id": actor.id,
                "source_id": source_id, "site": deepcopy(site),
                "course_id": course.course_id if course else None,
                "version": course.version if course else None, "scene": scene,
                "expires": min(session.expires_at, now + timedelta(hours=4)),
            }
    return {**deepcopy(site), "url": f"/api/v1/word-course-assets/{token}/{quote(site['entry'], safe='/')}"}


def attach_published_site(request, db, actor, course, lesson, scene):
    site = (lesson.get("interactive") or {}).get("wordSite")
    if site:
        lesson["interactive"]["wordSite"] = _issue(
            request, actor, site,
            source_id=lesson["interactive"]["sourceDocumentId"], course=course, scene=scene)
    return lesson


@router.get("/source-documents/{source_id}/word-course-preview")
def teacher_preview(source_id: str, request: Request, actor=Depends(require_roles("teacher", "admin"))):
    item = _settings_store(request).owned(source_id, actor)
    site = delivery_view(item)
    if not site:
        raise AppError(409, "WORD_COURSE_NOT_READY", "请先从制作成果进入讲解演示，准备课程网页")
    resolve_snapshot_file(_settings_store(request).storage_dir, site["snapshotId"], site["entry"])
    return {"wordSite": _issue(request, actor, site, source_id=source_id)}


@router.get("/word-course-assets/{token}/{path:path}")
def course_asset(token: str, path: str, request: Request, db=Depends(get_db)):
    # Sandboxed documents have an opaque origin and cannot carry the normal
    # authenticated resource fetches. The capability is bound to its issuing
    # live session, course version and enrolment on EVERY asset request.
    with _LOCK:
        grant = _grants(request).get(digest(token)) if 40 <= len(token) <= 100 else None
    if not grant or grant["expires"] <= utcnow():
        raise AppError(404, "WORD_COURSE_ASSET_UNAVAILABLE", "课程网页已失效，请刷新后重新打开")
    session = db.get(AuthSession, grant["session_id"])
    member = db.get(TenantMember, grant["member_id"])
    if (not session or session.revoked_at or session.expires_at <= utcnow()
            or session.member_id != grant["member_id"] or session.tenant_id != grant["tenant_id"]
            or not member or member.tenant_id != grant["tenant_id"] or member.status != "active"
            or member.user.status != "active" or member.user.must_set_password):
        raise AppError(404, "WORD_COURSE_ASSET_UNAVAILABLE", "课程网页已失效，请重新登录")
    if grant["course_id"]:
        from .courses import authorized_course
        from .course_publication import _identifier
        source = _settings_store(request).get(grant["source_id"])
        if _identifier(str(source.get("course_id", "")), "course") != grant["course_id"]:
            raise AppError(404, "WORD_COURSE_ASSET_UNAVAILABLE", "课程网页来源不匹配")
        course = authorized_course(db, member, grant["course_id"], grant["scene"], grant["version"])
        site = (course.lesson_json.get("interactive") or {}).get("wordSite") or {}
        if site.get("snapshotId") != grant["site"]["snapshotId"]:
            raise AppError(404, "WORD_COURSE_ASSET_UNAVAILABLE", "课程网页版本不匹配")
    else:
        item = _settings_store(request).owned(grant["source_id"], member)
        if (delivery_view(item) or {}).get("snapshotId") != grant["site"]["snapshotId"]:
            raise AppError(404, "WORD_COURSE_ASSET_UNAVAILABLE", "课程网页已更新，请重新预览")
    file = resolve_snapshot_file(_settings_store(request).storage_dir, grant["site"]["snapshotId"], path)
    from .word_authoring import _file_response
    return _file_response(request, file, preview_prefix=f"/api/v1/word-course-assets/{token}/")
