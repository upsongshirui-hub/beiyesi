import hmac
import json
import re

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .db import request_session
from .models import AuditLog, AuthSession, IdempotencyRecord, TenantMember, utcnow
from .security import csrf_for_session, digest


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str, details=None):
        self.status = status
        self.status_code = status
        self.code = code
        self.message = message
        self.details = details


def get_db(request: Request):
    yield from request_session(request)


def normalize_login_name(value: str) -> str:
    value = value.strip().casefold()
    if not re.fullmatch(r"[a-z0-9_.@-]{2,64}", value):
        raise AppError(422, "INVALID_LOGIN_NAME", "账号应为 2–64 位英文字母、数字、下划线或 . @ -")
    return value


def current_member(request: Request, db=Depends(get_db)) -> TenantMember:
    settings = request.app.state.settings
    token = request.cookies.get(settings.session_cookie, "")
    session = db.scalar(select(AuthSession).where(AuthSession.tenant_id == settings.tenant_id,
        AuthSession.token_hash == digest(token), AuthSession.revoked_at.is_(None), AuthSession.expires_at > utcnow())) if token else None
    if not session:
        raise AppError(401, "AUTH_REQUIRED", "请先登录")
    member = db.scalar(select(TenantMember).where(TenantMember.id == session.member_id,
        TenantMember.tenant_id == settings.tenant_id))
    if not member or member.status != "active" or member.user.status != "active" or member.user.must_set_password:
        raise AppError(401, "ACCOUNT_UNAVAILABLE", "账号尚未激活或已停用")
    request.state.auth_session = session
    request.state.member = member
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("X-CSRF-Token", "")
        if not csrf or not hmac.compare_digest(digest(csrf), session.csrf_hash):
            raise AppError(403, "CSRF_REJECTED", "页面身份校验已失效，请刷新后重试")
    return member


def require_roles(*roles):
    def dependency(member=Depends(current_member)):
        if member.role not in roles:
            raise AppError(403, "ROLE_FORBIDDEN", "当前账号没有此操作权限")
        return member
    return dependency


def audit(db, member, action, target_type, target_id, details=None):
    db.add(AuditLog(tenant_id=member.tenant_id, actor_member_id=member.id, action=action,
                    target_type=target_type, target_id=target_id, details_json=details or {}))


def _idempotency_parts(request, member, payload):
    key = request.headers.get("Idempotency-Key", "").strip()
    if not 8 <= len(key) <= 128:
        raise AppError(400, "IDEMPOTENCY_KEY_REQUIRED", "请提供 8–128 位的 Idempotency-Key")
    operation = request.method + " " + request.url.path
    hashed = digest(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str))
    return {"tenant_id": member.tenant_id, "member_id": member.id, "operation": operation, "key": key}, hashed


def begin_idempotency(db, request, member, payload):
    parts, hashed = _idempotency_parts(request, member, payload)
    record = db.scalar(select(IdempotencyRecord).filter_by(**parts).with_for_update())
    if record:
        if record.request_sha256 != hashed:
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "同一幂等键不能用于不同请求")
        if record.response_json is None:
            raise AppError(409, "REQUEST_IN_PROGRESS", "该操作正在处理，请稍后查询")
        return record.response_json
    try:
        with db.begin_nested():
            db.add(IdempotencyRecord(**parts, request_sha256=hashed))
            db.flush()
    except IntegrityError:
        raise AppError(409, "REQUEST_IN_PROGRESS", "同一操作正在处理，请重试")
    return None


def finish_idempotency(db, request, member, payload, result, status_code=200):
    parts, hashed = _idempotency_parts(request, member, payload)
    record = db.scalar(select(IdempotencyRecord).filter_by(**parts).with_for_update())
    if not record or record.request_sha256 != hashed:
        raise AppError(409, "IDEMPOTENCY_CONFLICT", "幂等记录不匹配")
    record.response_json = result
    record.status_code = status_code
    db.flush()


def identity_payload(member, session_token):
    return {"user_id": member.user_id, "member_id": member.id, "tenant_id": member.tenant_id,
            "display_name": member.display_name, "role": member.role,
            "phone": member.user.phone, "student_number": member.student_number,
            "login_name": member.user.login_name, "portal_path": "/" + member.role + "/",
            "csrf_token": csrf_for_session(session_token)}
