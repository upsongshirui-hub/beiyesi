"""Phone registration boundaries, against disposable SQLite databases only."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app.config import Settings
from app.main import create_app
from app.models import (AuthSession, AuthThrottle, Base, RegistrationChallenge,
                        Tenant, TenantMember, UserAccount, utcnow)
from app.security import digest, hash_password


ORIGIN = "http://testserver"
PASSWORD = "Register12345Safe"
PHONE = "13800138001"
PREFIX = "/api/v1"


@pytest.fixture
def registration(tmp_path):
    settings = Settings(database_url="sqlite:///" + (tmp_path / "registration.db").as_posix(),
                        allowed_origins=[ORIGIN], sms_mode="development", registration_mode="self_service",
                        qmd_storage_dir=str(tmp_path / "materials"),
                        media_storage_dir=str(tmp_path / "media"), ocr_queue_dir=str(tmp_path / "ocr"))
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with app.state.session_factory() as db:
        db.add(Tenant(id=settings.tenant_id, name="注册测试学校"))
        db.commit()
    clients = []

    def client(peer="127.0.0.1"):
        result = TestClient(app, client=(peer, 52000), headers={"Origin": ORIGIN})
        clients.append(result)
        return result

    yield app, settings, client
    for item in clients:
        item.close()
    app.state.engine.dispose()


def code(client, phone=PHONE, role="teacher"):
    result = client.post(PREFIX + "/auth/registration-code", json={"phone": phone, "role": role})
    assert result.status_code == 200, result.text
    return result.json()


def payload(challenge, phone=PHONE, role="teacher"):
    return {"phone": phone, "role": role, "display_name": "测试教师" if role == "teacher" else "测试学生",
            "password": PASSWORD, "challenge_id": challenge["challenge_id"],
            "code": challenge["development_code"]}


def register(client, data):
    return client.post(PREFIX + "/auth/register", json=data)


def clear_cooldown(app, settings, phone=PHONE):
    with app.state.session_factory() as db:
        key = digest(f"registration:{settings.tenant_id}:send:cooldown:{phone}")
        db.get(AuthThrottle, key).window_started_at = utcnow() - timedelta(seconds=61)
        db.commit()


@pytest.mark.parametrize("role", ["teacher", "student"])
def test_registration_creates_one_role_and_logs_in_without_fabricating_student_number(registration, role):
    app, settings, factory = registration
    client = factory()
    assert client.get(PREFIX + "/auth/registration-config").json() == {
        "enabled": True, "sms_mode": "development", "development_codes": True}
    challenge = code(client, "+86 " + PHONE, role)
    response = register(client, payload(challenge, PHONE, role))
    assert response.status_code == 201, response.text
    identity = response.json()
    assert identity["portal_path"] == f"/{role}/"
    assert identity["phone"] == PHONE
    assert identity["student_number"] is None
    assert identity["login_name"] == PHONE
    assert client.get(PREFIX + "/auth/me").json() == identity
    assert "httponly" in response.headers["set-cookie"].lower()
    with app.state.session_factory() as db:
        stored = db.get(RegistrationChallenge, challenge["challenge_id"])
        assert stored.used_at is not None
        assert stored.code_hash.startswith("scrypt$")
        assert challenge["development_code"] not in stored.code_hash
        account = db.scalar(select(UserAccount))
        assert account.password_hash != PASSWORD and account.status == "active"
        assert not account.must_set_password
        member = db.scalar(select(TenantMember))
        assert member.student_number is None
        assert member.provisioning_source == "phone_registration"
    second = register(factory(), payload(challenge, PHONE, role))
    assert second.status_code == 400
    fresh = factory()
    login = fresh.post(PREFIX + "/auth/login", json={
        "login_name": "+86" + PHONE, "password": PASSWORD, "requested_portal": role})
    assert login.status_code == 200, login.text
    # A self-registered teacher/student cannot reach admin-only operations.
    assert fresh.get(PREFIX + "/admin/members").status_code == 403
    wrong = fresh.post(PREFIX + "/auth/login", json={
        "login_name": PHONE, "password": PASSWORD, "requested_portal": "admin"})
    assert wrong.status_code == 403


def test_registration_disallows_admin_invalid_phone_and_blank_name(registration):
    app, settings, factory = registration
    client = factory()
    for phone, role in [(PHONE, "admin"), ("12800138001", "student"), ("not-a-phone", "teacher")]:
        result = client.post(PREFIX + "/auth/registration-code", json={"phone": phone, "role": role})
        assert result.status_code == 422
    challenge = code(client)
    data = payload(challenge)
    for field, value in [("role", "admin"), ("display_name", "   "), ("password", "onlyletters")]:
        invalid = dict(data, **{field: value})
        assert register(client, invalid).status_code == 422
    assert register(client, data).status_code == 201


def test_development_codes_require_explicit_mode_and_actual_loopback_peer(registration):
    app, settings, factory = registration
    for peer in ["203.0.113.4", "testclient"]:
        remote = factory(peer)
        response = remote.get(PREFIX + "/auth/registration-config", headers={"X-Forwarded-For": "127.0.0.1"})
        assert response.json()["enabled"] is False
        assert response.json()["development_codes"] is False
        sent = remote.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"},
                           headers={"X-Forwarded-For": "127.0.0.1"})
        assert sent.status_code == 403 and "development_code" not in sent.json()
    local = factory()
    challenge = code(local)
    remote_register = register(factory("203.0.113.4"), payload(challenge))
    assert remote_register.status_code == 403
    settings.sms_mode = "disabled"
    assert local.get(PREFIX + "/auth/registration-config").json()["enabled"] is False
    response = local.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "student"})
    assert response.status_code == 503
    assert register(local, payload(challenge)).status_code == 503


@pytest.mark.parametrize("sms_mode", ["development", "provider"])
@pytest.mark.parametrize("registration_mode", ["invite", "unknown", ""])
def test_invitation_gate_rejects_both_post_routes_even_with_an_existing_code(
        registration, sms_mode, registration_mode):
    app, settings, factory = registration
    client = factory()
    challenge = code(client)
    delivered = []
    app.state.registration_sms_sender = lambda *args: delivered.append(args)
    settings.sms_mode = sms_mode
    settings.registration_mode = registration_mode
    config = client.get(PREFIX + "/auth/registration-config").json()
    assert config == {"enabled": False, "sms_mode": sms_mode, "development_codes": False}
    for result in [
        client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"}),
        register(client, payload(challenge)),
    ]:
        assert result.status_code == 403, result.text
        assert result.json()["code"] == "REGISTRATION_INVITE_ONLY"
        assert "development_code" not in result.json()
    assert delivered == []
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(UserAccount)) == 0
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0
        assert db.scalar(select(func.count()).select_from(RegistrationChallenge)) == 1
        stored = db.get(RegistrationChallenge, challenge["challenge_id"])
        assert stored.used_at is None and stored.attempts == 0


def test_registration_mode_is_invite_unless_explicitly_enabled(monkeypatch):
    monkeypatch.delenv("REGISTRATION_MODE", raising=False)
    assert Settings().registration_mode == "invite"
    monkeypatch.setenv("REGISTRATION_MODE", " self_service ")
    assert Settings().registration_mode == "self_service"


def test_sending_cooldown_phone_limit_and_ip_limit_are_enforced(registration):
    app, settings, factory = registration
    settings.registration_phone_hour_limit = 2
    settings.registration_ip_hour_limit = 4
    client = factory()
    code(client)
    duplicate = client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "student"})
    assert duplicate.status_code == 429 and duplicate.json()["details"]["retry_after"] > 0
    clear_cooldown(app, settings)
    code(client)
    clear_cooldown(app, settings)
    limited = client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"})
    assert limited.status_code == 429
    # The above unsuccessful send consumed an IP attempt too; another number
    # can use the last allowed attempt, then that IP is rate limited.
    code(client, "13800138002")
    ip_limited = client.post(PREFIX + "/auth/registration-code", json={"phone": "13800138003", "role": "student"})
    assert ip_limited.status_code == 429


def test_wrong_code_role_binding_attempt_limit_expiration_and_resend(registration):
    app, settings, factory = registration
    client = factory()
    challenge = code(client)
    wrong = payload(challenge, role="student")
    assert register(client, wrong).status_code == 400
    wrong = payload(challenge)
    wrong["code"] = "000000" if wrong["code"] != "000000" else "999999"
    for _ in range(settings.registration_verify_limit - 1):
        assert register(client, wrong).status_code == 400
    assert register(client, payload(challenge)).status_code == 400
    clear_cooldown(app, settings)
    second = code(client)
    with app.state.session_factory() as db:
        db.get(RegistrationChallenge, second["challenge_id"]).expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert register(client, payload(second)).status_code == 400
    clear_cooldown(app, settings)
    third = code(client)
    clear_cooldown(app, settings)
    fourth = code(client, role="student")
    assert register(client, payload(third)).status_code == 400
    assert register(client, payload(fourth, role="student")).status_code == 201


def test_old_username_account_cannot_be_overwritten(registration):
    app, settings, factory = registration
    with app.state.session_factory() as db:
        user = UserAccount(tenant_id=settings.tenant_id, login_name=PHONE,
            password_hash=hash_password(PASSWORD), status="active", must_set_password=False)
        db.add(user)
        db.flush()
        db.add(TenantMember(tenant_id=settings.tenant_id, user_id=user.id, role="student",
            student_number="20260001", display_name="旧学生"))
        db.commit()
    client = factory()
    response = client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"})
    assert response.status_code == 409
    response = client.post(PREFIX + "/auth/login", json={
        "login_name": PHONE, "password": PASSWORD, "requested_portal": "student"})
    assert response.status_code == 200
    assert response.json()["phone"] is None
    assert response.json()["student_number"] == "20260001"
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(UserAccount)) == 1


def test_concurrent_registration_consumes_challenge_once(registration):
    app, settings, factory = registration
    data = payload(code(factory()))
    barrier = Barrier(2)

    def submit():
        with TestClient(app, client=("127.0.0.1", 52000), headers={"Origin": ORIGIN}) as client:
            barrier.wait(timeout=10)
            return register(client, data).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(lambda _: submit(), range(2)))
    assert results == [201, 400]
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(UserAccount)) == 1
        assert db.scalar(select(func.count()).select_from(TenantMember)) == 1
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 1


def test_provider_adapter_never_exposes_code_and_failure_cannot_retry_without_cooldown(registration):
    app, settings, factory = registration
    settings.sms_mode = "provider"
    client = factory("203.0.113.4")
    assert client.get(PREFIX + "/auth/registration-config").json()["enabled"] is False
    assert client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"}).status_code == 503
    delivered = []
    app.state.registration_sms_sender = lambda phone, value, expires: delivered.append((phone, value, expires))
    response = client.post(PREFIX + "/auth/registration-code", json={"phone": PHONE, "role": "teacher"})
    assert response.status_code == 200
    assert "development_code" not in response.json()
    data = {**response.json(), "development_code": delivered[0][1]}
    assert delivered[0][0] == PHONE and delivered[0][2] == 300
    assert register(client, payload(data)).status_code == 201

    def failed_delivery(*args):
        raise RuntimeError("Synthetic provider failure")

    app.state.registration_sms_sender = failed_delivery
    request = {"phone": "13800138002", "role": "student"}
    assert client.post(PREFIX + "/auth/registration-code", json=request).status_code == 502
    assert client.post(PREFIX + "/auth/registration-code", json=request).status_code == 429
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(RegistrationChallenge)) == 1


def test_phone_migration_preserves_legacy_member_session_and_allows_null_student_number(tmp_path, monkeypatch):
    database_url = "sqlite:///" + (tmp_path / "migration.db").as_posix()
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "124a44d63d92")
    settings = Settings(database_url=database_url, allowed_origins=[ORIGIN], sms_mode="development",
                        registration_mode="self_service", qmd_storage_dir=str(tmp_path / "materials"),
                        media_storage_dir=str(tmp_path / "media"), ocr_queue_dir=str(tmp_path / "ocr"))
    engine = create_engine(database_url)
    user_id, member_id, session_id = [str(uuid4()) for _ in range(3)]
    now = utcnow()
    with engine.begin() as db:
        db.execute(text("INSERT INTO tenant (id,name,status,created_at) VALUES (:id,'迁移学校','active',:now)"),
                   {"id": settings.tenant_id, "now": now})
        db.execute(text("INSERT INTO user_account (id,tenant_id,login_name,password_hash,status,must_set_password,created_at) VALUES (:id,:tenant,'legacy_student',:password,'active',0,:now)"),
                   {"id": user_id, "tenant": settings.tenant_id, "password": hash_password(PASSWORD), "now": now})
        db.execute(text("INSERT INTO tenant_member (id,tenant_id,user_id,role,student_number,display_name,provisioning_source,status,created_at) VALUES (:id,:tenant,:user,'student','000001','旧学生','roster_import','active',:now)"),
                   {"id": member_id, "tenant": settings.tenant_id, "user": user_id, "now": now})
        db.execute(text("INSERT INTO auth_session (id,tenant_id,member_id,token_hash,csrf_hash,expires_at,created_at) VALUES (:id,:tenant,:member,:token,:csrf,:expiry,:now)"),
                   {"id": session_id, "tenant": settings.tenant_id, "member": member_id,
                    "token": digest("legacy-session"), "csrf": digest("legacy-csrf"), "expiry": now + timedelta(hours=1), "now": now})
    engine.dispose()
    command.upgrade(config, "head")
    app = create_app(settings)
    with app.state.session_factory() as db:
        assert db.get(UserAccount, user_id).login_name == "legacy_student"
        assert db.get(UserAccount, user_id).phone is None
        assert db.get(TenantMember, member_id).student_number == "000001"
        assert db.get(AuthSession, session_id).member_id == member_id
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []
    with TestClient(app, client=("127.0.0.1", 52000), headers={"Origin": ORIGIN}) as client:
        result = register(client, payload(code(client, role="student"), role="student"))
        assert result.status_code == 201, result.text
        login = client.post(PREFIX + "/auth/login", json={
            "login_name": "legacy_student", "password": PASSWORD, "requested_portal": "student"})
        assert login.status_code == 200
    app.state.engine.dispose()
