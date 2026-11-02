from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from .core import (AppError, audit, begin_idempotency, current_member, finish_idempotency,
                   get_db, identity_payload, normalize_login_name, require_roles)
from .models import (ActivationToken, AuthSession, AuthThrottle, Tenant, TenantMember,
                     UserAccount, utcnow)
from .security import csrf_for_session, digest, hash_password, password_validation_error, random_token, verify_password

router = APIRouter()
_DUMMY_HASH = hash_password("not-a-real-account-87354")


class LoginInput(BaseModel):
    login_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=256)
    requested_portal: Literal["teacher", "student", "admin"]


class ActivateInput(BaseModel):
    login_name: str = Field(min_length=1, max_length=120)
    activation_code: str = Field(min_length=8, max_length=160)
    password: str = Field(min_length=8, max_length=128)


class PasswordInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class TeacherInput(BaseModel):
    login_name: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)


class AuthIdentity(BaseModel):
    user_id: str
    member_id: str
    tenant_id: str
    display_name: str
    role: Literal["admin", "teacher", "student"]
    login_name: str
    phone: str | None = None
    student_number: str | None = None
    portal_path: str
    csrf_token: str


def _check_password(password):
    error = password_validation_error(password)
    if error:
        raise AppError(422, "WEAK_PASSWORD", error)


def _throttle(db, request, login_name, action="login"):
    settings = request.app.state.settings
    now = utcnow()
    peer = request.client.host if request.client else "unknown"
    # Do not trust spoofable forwarded headers for rate-limit identity.
    specs = [(f"{action}:account:{settings.tenant_id}:{login_name}", settings.login_limit),
             (f"{action}:ip:{settings.tenant_id}:{peer}", settings.login_ip_limit)]
    for raw, limit in specs:
        key = digest(raw)
        if db.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
            db.execute(insert(AuthThrottle).values(key=key, attempts=0, window_started_at=now).on_conflict_do_nothing())
        bucket = db.scalar(select(AuthThrottle).where(AuthThrottle.key == key).with_for_update())
        if not bucket:
            bucket = AuthThrottle(key=key, attempts=0, window_started_at=now)
            db.add(bucket)
        if now - bucket.window_started_at >= timedelta(seconds=settings.login_window_seconds):
            bucket.window_started_at = now
            bucket.attempts = 0
        if bucket.attempts >= limit:
            db.commit()
            raise AppError(429, "AUTH_RATE_LIMITED", "尝试次数过多，请稍后重试")
        bucket.attempts += 1
    db.flush()


def _revoke_sessions(db, member):
    db.execute(update(AuthSession).where(AuthSession.tenant_id == member.tenant_id,
        AuthSession.member_id == member.id, AuthSession.revoked_at.is_(None)).values(revoked_at=utcnow()))


def issue_activation(db, member, actor_member_id, expires_hours=24):
    if member.status != "active" or member.user.status == "disabled":
        raise AppError(409, "ACCOUNT_UNAVAILABLE", "已停用账号不能签发激活码")
    # Serialize issue/activate/reset against the same account on PostgreSQL.
    db.scalar(select(UserAccount).where(UserAccount.id == member.user_id,
        UserAccount.tenant_id == member.tenant_id).with_for_update())
    now = utcnow()
    db.execute(update(ActivationToken).where(ActivationToken.tenant_id == member.tenant_id,
        ActivationToken.member_id == member.id, ActivationToken.used_at.is_(None)).values(used_at=now))
    code = random_token()
    expiry = now + timedelta(hours=expires_hours)
    db.add(ActivationToken(tenant_id=member.tenant_id, member_id=member.id, token_hash=digest(code),
                           expires_at=expiry, created_by=actor_member_id))
    member.user.password_hash = None
    member.user.must_set_password = True
    member.user.status = "pending"
    _revoke_sessions(db, member)
    db.flush()
    return {"activation_code": code, "expires_at": expiry.isoformat()}


@router.post("/auth/login", response_model=AuthIdentity)
def login(payload: LoginInput, request: Request, response: Response, db=Depends(get_db)):
    if payload.login_name.strip().startswith("+86"):
        from .sms import normalize_phone
        name = normalize_phone(payload.login_name)
    else:
        name = normalize_login_name(payload.login_name)
    _throttle(db, request, name)
    user = db.scalar(select(UserAccount).where(UserAccount.tenant_id == request.app.state.settings.tenant_id,
        UserAccount.login_name == name).with_for_update())
    valid = verify_password(payload.password, user.password_hash if user and user.password_hash else _DUMMY_HASH)
    member = db.scalar(select(TenantMember).where(TenantMember.tenant_id == request.app.state.settings.tenant_id,
        TenantMember.user_id == user.id)) if user else None
    if not valid or not user or not member or user.status != "active" or user.must_set_password or member.status != "active":
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "账号或密码不正确，或账号尚未激活")
    if member.role != payload.requested_portal:
        db.commit()
        raise AppError(403, "PORTAL_MISMATCH", "账号与所选登录入口不匹配")
    settings = request.app.state.settings
    old_raw = request.cookies.get(settings.session_cookie)
    if old_raw:
        db.execute(update(AuthSession).where(AuthSession.token_hash == digest(old_raw),
                   AuthSession.tenant_id == member.tenant_id).values(revoked_at=utcnow()))
    raw = random_token()
    db.add(AuthSession(tenant_id=member.tenant_id, member_id=member.id, token_hash=digest(raw),
        csrf_hash=digest(csrf_for_session(raw)), expires_at=utcnow() + timedelta(hours=settings.session_hours)))
    account_key = digest(f"login:account:{settings.tenant_id}:{name}")
    db.get(AuthThrottle, account_key).attempts = 0
    audit(db, member, "auth.login", "user_account", member.user_id)
    db.commit()
    response.set_cookie(settings.session_cookie, raw, max_age=settings.session_hours*3600,
                        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return identity_payload(member, raw)


@router.get("/auth/me", response_model=AuthIdentity)
def me(request: Request, member=Depends(current_member)):
    return identity_payload(member, request.cookies[request.app.state.settings.session_cookie])


@router.post("/auth/logout")
def logout(request: Request, response: Response, member=Depends(current_member), db=Depends(get_db)):
    request.state.auth_session.revoked_at = utcnow()
    audit(db, member, "auth.logout", "user_account", member.user_id)
    db.commit()
    response.delete_cookie(request.app.state.settings.session_cookie, path="/")
    return {"message": "已退出登录"}


@router.post("/auth/activate")
def activate(payload: ActivateInput, request: Request, db=Depends(get_db)):
    name = normalize_login_name(payload.login_name)
    _check_password(payload.password)
    _throttle(db, request, name, "activate")
    user = db.scalar(select(UserAccount).where(UserAccount.tenant_id == request.app.state.settings.tenant_id,
        UserAccount.login_name == name).with_for_update())
    member = db.scalar(select(TenantMember).where(TenantMember.tenant_id == request.app.state.settings.tenant_id,
        TenantMember.user_id == user.id)) if user else None
    token = db.scalar(select(ActivationToken).where(ActivationToken.tenant_id == request.app.state.settings.tenant_id,
        ActivationToken.member_id == member.id, ActivationToken.token_hash == digest(payload.activation_code),
        ActivationToken.used_at.is_(None), ActivationToken.expires_at > utcnow()).with_for_update()) if member else None
    if not token or not member or member.status != "active" or user.status == "disabled":
        db.commit()
        raise AppError(400, "INVALID_ACTIVATION", "账号或激活码无效、已使用或已过期")
    token.used_at = utcnow()
    user.password_hash = hash_password(payload.password)
    user.status = "active"
    user.must_set_password = False
    _revoke_sessions(db, member)
    audit(db, member, "auth.activated", "user_account", user.id)
    db.commit()
    return {"message": "激活成功，请使用新密码登录"}


@router.post("/auth/change-password")
def change_password(payload: PasswordInput, request: Request, response: Response,
                    member=Depends(current_member), db=Depends(get_db)):
    _check_password(payload.new_password)
    _throttle(db, request, member.user.login_name, "change_password")
    user = db.scalar(select(UserAccount).where(UserAccount.id == member.user_id,
        UserAccount.tenant_id == member.tenant_id).with_for_update().execution_options(populate_existing=True))
    if not verify_password(payload.current_password, user.password_hash):
        db.commit()
        raise AppError(400, "CURRENT_PASSWORD_INVALID", "当前密码不正确")
    user.password_hash = hash_password(payload.new_password)
    _revoke_sessions(db, member)
    audit(db, member, "auth.password_changed", "user_account", user.id)
    db.commit()
    response.delete_cookie(request.app.state.settings.session_cookie, path="/")
    return {"message": "密码已修改，请重新登录"}


@router.post("/admin/teachers", status_code=201)
def create_teacher(payload: TeacherInput, request: Request, member=Depends(require_roles("admin")), db=Depends(get_db)):
    data = payload.model_dump()
    prior = begin_idempotency(db, request, member, data)
    if prior is not None:
        return prior
    name = normalize_login_name(payload.login_name)
    if not payload.display_name.strip():
        raise AppError(422, "INVALID_DISPLAY_NAME", "姓名不能为空")
    db.scalar(select(Tenant).where(Tenant.id == member.tenant_id).with_for_update())
    if db.scalar(select(UserAccount).where(UserAccount.tenant_id == member.tenant_id, UserAccount.login_name == name)):
        raise AppError(409, "LOGIN_NAME_EXISTS", "账号已存在，不能覆盖其身份或凭据")
    user = UserAccount(tenant_id=member.tenant_id, login_name=name)
    db.add(user)
    db.flush()
    teacher = TenantMember(tenant_id=member.tenant_id, user_id=user.id, role="teacher",
                           display_name=payload.display_name.strip(), provisioning_source="admin_created")
    db.add(teacher)
    db.flush()
    result = {"user_id": user.id, "member_id": teacher.id, "login_name": name,
              "display_name": teacher.display_name, "role": "teacher", "status": "pending"}
    audit(db, member, "teacher.created", "tenant_member", teacher.id)
    finish_idempotency(db, request, member, data, result, 201)
    db.commit()
    return result


@router.post("/admin/members/{member_id}/activation")
def create_activation(member_id: str, request: Request, member=Depends(require_roles("admin")), db=Depends(get_db)):
    prior = begin_idempotency(db, request, member, {})
    if prior is not None:
        raise AppError(409, "ACTIVATION_CODE_ALREADY_SHOWN", "激活码仅显示一次；如已遗失，请明确重新签发（旧码将失效）")
    target = db.scalar(select(TenantMember).where(TenantMember.id == member_id, TenantMember.tenant_id == member.tenant_id))
    if not target:
        raise AppError(404, "MEMBER_NOT_FOUND", "成员不存在")
    if target.role == "admin":
        raise AppError(403, "ADMIN_ACTIVATION_FORBIDDEN", "管理员凭据须通过受控管理流程重置")
    result = issue_activation(db, target, member.id, request.app.state.settings.activation_hours)
    result.update(member_id=target.id, login_name=target.user.login_name)
    audit(db, member, "activation.issued", "tenant_member", target.id)
    # Never persist the one-time code in replay records or audit logs.
    finish_idempotency(db, request, member, {}, {"issued": True, "member_id": target.id})
    db.commit()
    return result
