"""Select independent portal sessions without granting a role from client hints."""
from __future__ import annotations

from urllib.parse import urlsplit

from sqlalchemy import select

from .core import AppError
from .models import AuthSession, TenantMember, utcnow
from .security import digest

PORTALS = ("admin", "teacher", "student")


def cookie_name(settings, portal: str) -> str:
    return f"{settings.session_cookie}_{portal}"


def _page_portal(path: str) -> str | None:
    for portal in PORTALS:
        if path == f"/{portal}" or path.startswith(f"/{portal}/"):
            return portal
    if path == "/portal-assets/published-lesson.html":
        return "student"
    return None


def request_portal(request) -> str | None:
    explicit = request.headers.get("X-Jinke-Portal")
    if explicit is not None:
        if explicit not in PORTALS:
            raise AppError(422, "INVALID_PORTAL", "登录入口无效，请重新打开所属入口")
        return explicit
    for prefix, role in (
        ("/api/v1/xueyuan/assets/", "student"),
        ("/api/v1/admin/academy/assets/", "admin"),
        ("/api/v1/teacher/academy/assets/", "teacher"),
    ):
        if request.url.path.startswith(prefix):
            return role
    # Native downloads, EventSource and media elements cannot set a custom
    # header. Only an exact same-origin page can provide their portal context.
    try:
        reference = urlsplit(request.headers.get("referer", ""))
        origin = urlsplit(str(request.url))
        if (reference.scheme in {"http", "https"} and not reference.username
                and not reference.password and reference.scheme == origin.scheme
                and reference.hostname == origin.hostname and reference.port == origin.port):
            portal = _page_portal(reference.path)
            if portal:
                return portal
    except ValueError:
        pass
    portal = _page_portal(request.url.path)
    if portal:
        return portal
    # Work previews use native navigation and deliberately send no referrer.
    parts = request.url.path.split('/')
    if (request.method == 'GET' and len(parts) == 7 and parts[:3] == ['', 'api', 'v1']
            and parts[3] in ('teacher', 'student') and parts[4] == 'works' and parts[5]
            and (parts[6] == 'content' or (parts[3]=='teacher' and parts[6]=='bundle-file'))):
        return parts[3]
    # Published course media are exclusively student endpoints. Generated Word
    # pages use their existing session-bound capability grants instead.
    if request.url.path.startswith("/api/v1/courses/"):
        return "student"
    return None


def _lookup(db, settings, token: str | None, portal: str | None = None):
    if not token:
        return None
    statement = select(AuthSession).join(TenantMember, (
        (TenantMember.id == AuthSession.member_id)
        & (TenantMember.tenant_id == AuthSession.tenant_id)
    )).where(AuthSession.tenant_id == settings.tenant_id,
             AuthSession.token_hash == digest(token), AuthSession.revoked_at.is_(None),
             AuthSession.expires_at > utcnow())
    if portal:
        statement = statement.where(TenantMember.role == portal)
    return db.scalar(statement)


def select_session(request, db):
    settings = request.app.state.settings
    portal = request_portal(request)
    if portal:
        name = cookie_name(settings, portal)
        # A present but invalid role cookie must not resurrect an older login.
        if name not in request.cookies:
            name = settings.session_cookie
        token = request.cookies.get(name, "")
        session = _lookup(db, settings, token, portal)
        if session:
            return session, token, name
        raise AppError(401, "AUTH_REQUIRED", "请先登录当前入口")
    candidates = {}
    for role in PORTALS:
        name = cookie_name(settings, role)
        token = request.cookies.get(name, "")
        session = _lookup(db, settings, token, role)
        if session:
            candidates[session.id] = (session, token, name)
    legacy_token = request.cookies.get(settings.session_cookie, "")
    legacy = _lookup(db, settings, legacy_token)
    if legacy:
        member = db.get(TenantMember, legacy.member_id)
        if cookie_name(settings, member.role) not in request.cookies:
            candidates[legacy.id] = (legacy, legacy_token, settings.session_cookie)
    if len(candidates) > 1:
        raise AppError(401, "AUTH_PORTAL_REQUIRED", "请从管理员、教师或学生入口打开此页面")
    if not candidates:
        raise AppError(401, "AUTH_REQUIRED", "请先登录")
    return next(iter(candidates.values()))


def revoke_previous_portal_session(request, db, portal: str) -> bool:
    """Replace this browser's current role only; leave other role sessions live."""
    settings = request.app.state.settings
    legacy_matched = False
    for name in (cookie_name(settings, portal), settings.session_cookie):
        session = _lookup(db, settings, request.cookies.get(name), portal)
        if session:
            session.revoked_at = utcnow()
            legacy_matched = legacy_matched or name == settings.session_cookie
    return legacy_matched


def set_session_cookie(request, response, portal: str, token: str, *, clear_legacy: bool = False):
    settings = request.app.state.settings
    response.set_cookie(cookie_name(settings, portal), token, max_age=settings.session_hours * 3600,
                        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    if clear_legacy:
        response.delete_cookie(settings.session_cookie, path="/", secure=settings.cookie_secure,
                               httponly=True, samesite="lax")


def clear_session_cookie(request, response):
    settings = request.app.state.settings
    # The selected legacy cookie is removed only when it authenticated this
    # request; a legacy login for another role is deliberately retained.
    response.delete_cookie(request.state.selected_session_cookie, path="/",
                           secure=settings.cookie_secure, httponly=True, samesite="lax")
