"""Self-service phone registration for teachers and students."""
from datetime import timedelta
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update

from .auth import AuthIdentity, _check_password
from .core import AppError, audit, get_db, identity_payload
from .models import (AuthSession, AuthThrottle, RegistrationChallenge, Tenant,
                     TenantMember, UserAccount, new_id, utcnow)
from .security import csrf_for_session, digest, hash_password, random_token, verify_password
from .sms import normalize_phone, registration_config, require_registration, send_registration_code


router = APIRouter()


class RegistrationCodeInput(BaseModel):
    phone: str = Field(min_length=11, max_length=24)
    role: Literal["teacher", "student"]


class RegistrationInput(RegistrationCodeInput):
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(pattern=r"^[0-9]{6}$")


class RegistrationConfigOutput(BaseModel):
    enabled: bool
    sms_mode: Literal["disabled", "development", "provider"]
    development_codes: bool


class RegistrationCodeOutput(BaseModel):
    challenge_id: str
    expires_in: int
    resend_after: int
    development_code: str | None = None


def _limits(db, settings, specs):
    """Persist failed-attempt budgets, with cross-worker row locks on PostgreSQL.

    SQLite requests use BEGIN IMMEDIATE in request_session. The unique bucket
    key plus PostgreSQL upsert prevents first-request races across workers.
    """
    now = utcnow()
    for label, limit, seconds in sorted(specs):
        key = digest(f"registration:{settings.tenant_id}:{label}")
        if db.bind.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
            db.execute(insert(AuthThrottle).values(key=key, attempts=0, window_started_at=now)
                       .on_conflict_do_nothing())
        bucket = db.scalar(select(AuthThrottle).where(AuthThrottle.key == key).with_for_update())
        if bucket is None:
            bucket = AuthThrottle(key=key, attempts=0, window_started_at=now)
            db.add(bucket)
        elapsed = (now - bucket.window_started_at).total_seconds()
        if elapsed >= seconds:
            bucket.attempts = 0
            bucket.window_started_at = now
            elapsed = 0
        if bucket.attempts >= limit:
            db.commit()
            raise AppError(429, "REGISTRATION_RATE_LIMITED", "操作过于频繁，请稍后重试",
                           {"retry_after": max(1, int(seconds - elapsed + 1))})
        bucket.attempts += 1
    db.flush()


def _active_tenant(db, settings):
    tenant = db.get(Tenant, settings.tenant_id)
    if not tenant or tenant.status != "active":
        raise AppError(503, "REGISTRATION_UNAVAILABLE", "平台尚未完成初始化或已停用，请联系平台负责人")


def _existing_phone(db, tenant_id, phone):
    # A legacy account may already have used the same number as its username.
    # It must never be replaced or silently attached to another role.
    return db.scalar(select(UserAccount.id).where(UserAccount.tenant_id == tenant_id,
        or_(UserAccount.phone == phone, UserAccount.login_name == phone)))


def _code_material(challenge_id, phone, role, code):
    # The low-entropy six-digit code is salted and deliberately expensive to
    # guess offline; role/phone binding also prevents token transplantation.
    return f"registration-v1:{challenge_id}:{phone}:{role}:{code}"


@router.get("/auth/registration-config", response_model=RegistrationConfigOutput)
def get_registration_config(request: Request):
    return registration_config(request)


@router.post("/auth/registration-code", response_model=RegistrationCodeOutput, response_model_exclude_none=True)
def registration_code(payload: RegistrationCodeInput, request: Request, db=Depends(get_db)):
    config = require_registration(request)
    settings = request.app.state.settings
    phone = normalize_phone(payload.phone)
    _active_tenant(db, settings)
    peer = request.client.host if request.client else "unknown"
    _limits(db, settings, [
        (f"send:cooldown:{phone}", 1, settings.registration_resend_seconds),
        (f"send:phone:{phone}", settings.registration_phone_hour_limit, 3600),
        (f"send:ip:{peer}", settings.registration_ip_hour_limit, 3600),
    ])
    if _existing_phone(db, settings.tenant_id, phone):
        db.commit()
        raise AppError(409, "PHONE_ALREADY_REGISTERED", "该手机号已存在账号，请直接登录")
    code = f"{secrets.randbelow(1000000):06d}"
    challenge_id = new_id()
    code_hash = hash_password(_code_material(challenge_id, phone, payload.role, code))
    try:
        send_registration_code(request, phone, code)
    except AppError:
        # A failing provider must not allow unlimited outbound retry attempts.
        db.commit()
        raise
    now = utcnow()
    db.execute(update(RegistrationChallenge).where(
        RegistrationChallenge.tenant_id == settings.tenant_id,
        RegistrationChallenge.phone == phone,
        RegistrationChallenge.used_at.is_(None)).values(used_at=now))
    db.add(RegistrationChallenge(id=challenge_id, tenant_id=settings.tenant_id,
        phone=phone, role=payload.role, code_hash=code_hash,
        expires_at=now + timedelta(seconds=settings.registration_code_seconds)))
    db.commit()
    result = {"challenge_id": challenge_id, "expires_in": settings.registration_code_seconds,
              "resend_after": settings.registration_resend_seconds}
    if config["development_codes"]:
        result["development_code"] = code
    return result


@router.post("/auth/register", response_model=AuthIdentity, status_code=201)
def register(payload: RegistrationInput, request: Request, response: Response, db=Depends(get_db)):
    require_registration(request)
    settings = request.app.state.settings
    phone = normalize_phone(payload.phone)
    name = payload.display_name.strip()
    if not name:
        raise AppError(422, "INVALID_DISPLAY_NAME", "姓名不能为空")
    _check_password(payload.password)
    _active_tenant(db, settings)
    peer = request.client.host if request.client else "unknown"
    _limits(db, settings, [
        (f"verify:phone:{phone}", settings.registration_verify_ip_limit, 3600),
        (f"verify:ip:{peer}", settings.registration_verify_ip_limit, 3600),
    ])
    token = db.scalar(select(RegistrationChallenge).where(
        RegistrationChallenge.id == payload.challenge_id,
        RegistrationChallenge.tenant_id == settings.tenant_id).with_for_update())
    now = utcnow()
    if (not token or token.used_at or token.expires_at <= now or
            token.attempts >= settings.registration_verify_limit):
        db.commit()
        raise AppError(400, "INVALID_REGISTRATION_CODE", "验证码无效、已使用或已过期，请重新获取")
    valid = (token.phone == phone and token.role == payload.role and
             verify_password(_code_material(token.id, phone, payload.role, payload.code), token.code_hash))
    if not valid:
        token.attempts += 1
        if token.attempts >= settings.registration_verify_limit:
            token.used_at = now
        db.commit()
        raise AppError(400, "INVALID_REGISTRATION_CODE", "验证码不正确，请核对手机号、身份和验证码")
    if _existing_phone(db, settings.tenant_id, phone):
        token.used_at = now
        db.commit()
        raise AppError(409, "PHONE_ALREADY_REGISTERED", "该手机号已存在账号，请直接登录")
    # Code consumption, account creation, and session issuance are committed
    # together. The challenge lock and unique indexes reject concurrent reuse.
    token.used_at = now
    user = UserAccount(tenant_id=settings.tenant_id, login_name=phone, phone=phone,
        password_hash=hash_password(payload.password), status="active", must_set_password=False)
    db.add(user)
    db.flush()
    member = TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role=payload.role,
        display_name=name, student_number=None, provisioning_source="phone_registration", status="active")
    db.add(member)
    db.flush()
    old_raw = request.cookies.get(settings.session_cookie)
    if old_raw:
        db.execute(update(AuthSession).where(AuthSession.token_hash == digest(old_raw),
            AuthSession.tenant_id == settings.tenant_id).values(revoked_at=now))
    raw = random_token()
    db.add(AuthSession(tenant_id=settings.tenant_id, member_id=member.id, token_hash=digest(raw),
        csrf_hash=digest(csrf_for_session(raw)), expires_at=now + timedelta(hours=settings.session_hours)))
    audit(db, member, "auth.registered", "user_account", user.id, {"source": "phone_registration"})
    db.commit()
    response.set_cookie(settings.session_cookie, raw, max_age=settings.session_hours * 3600,
                        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return identity_payload(member, raw)
