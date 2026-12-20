"""Short lived, session-bound access to immutable runnable Word course assets."""
from __future__ import annotations

from copy import deepcopy
from datetime import timedelta
import secrets
from threading import RLock
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select

from .core import AppError, get_db, require_roles
from .models import AuthSession, PublishedCourse, TenantMember, utcnow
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


def _teacher_release(db, actor, course_id, version):
    course = db.scalar(select(PublishedCourse).where(
        PublishedCourse.tenant_id == actor.tenant_id,
        PublishedCourse.teacher_member_id == actor.id,
        PublishedCourse.course_id == course_id,
        PublishedCourse.status == "published",
    ))
    if not course or actor.role != "teacher":
        raise AppError(404, "COURSE_UNAVAILABLE", "网页已撤回或不可用，请刷新网页库。")
    if course.version != version:
        raise AppError(409, "COURSE_VERSION_CHANGED", "发布版本已更新，请刷新网页库。")
    return course


@router.get("/teacher/published-courses/{course_id}/preview")
def teacher_release_preview(course_id: str, version: str, request: Request, db=Depends(get_db),
                            actor=Depends(require_roles("teacher"))):
    # Never prepare a draft or impersonate a student to view a published lesson.
    course = _teacher_release(db, actor, course_id, version)
    preview = deepcopy(course.lesson_json.get("interactive"))
    if not preview:
        raise AppError(409, "PREVIEW_UNAVAILABLE", "旧版课程没有可直接打开的教学网页。")
    source_id = preview.get("sourceDocumentId")
    if not source_id:
        raise AppError(409, "PREVIEW_UNAVAILABLE", "此课程缺少来源记录，暂时无法预览。")
    store = _settings_store(request)
    item = store.owned(source_id, actor)
    from .course_publication import _identifier
    if _identifier(str(item.get("course_id", "")), "course") != course_id:
        raise AppError(404, "COURSE_UNAVAILABLE", "网页来源与发布课程不匹配。")
    site = preview.get("wordSite")
    if site:
        resolve_snapshot_file(store.storage_dir, site["snapshotId"], site["entry"])
        preview["wordSite"] = _issue(request, actor, site, source_id=source_id, course=course,
                                     scene="teacher-preview")
    scene = "teacher-preview"
    query = f"?scene={quote(scene, safe='')}&version={quote(course.version, safe='')}"
    preview.update(
        courseId=course.course_id, version=course.version,
        mediaBase=f"/api/v1/courses/{quote(course.course_id, safe='')}/media/", mediaQuery=query,
        narrationAudioBase=f"/api/v1/courses/{quote(course.course_id, safe='')}/narration-audio/",
        narrationAudioQuery=query,
    )
    return preview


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
        if grant["scene"] == "teacher-preview":
            course = _teacher_release(db, member, grant["course_id"], grant["version"])
        else:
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
    prefix = f"/api/v1/word-course-assets/{token}/"
    response = _file_response(request, file, preview_prefix=prefix)
    if grant["course_id"] and grant["scene"] != "teacher-preview" and file.suffix.lower() in {".html", ".htm"}:
        # Replace only the injected adapter, never the snapshot, CSP or author/teacher preview.
        from xueyuan.neizhi_tupu import student_runtime
        student_runtime(response, str(request.base_url).rstrip("/") + prefix)
    return response
