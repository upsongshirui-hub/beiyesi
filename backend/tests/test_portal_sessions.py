"""Three portal sessions share one browser jar without sharing identities.

All accounts, cookies and database rows are disposable test_m1 fixtures. These
checks do not start a model job, contact a provider or read deployment secrets.
"""
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuthSession
from app.security import digest
from test_m1 import (ADMIN_PASSWORD, ORIGIN, PASSWORD, PREFIX, error, ok,
                     setup, student, teacher)


ROLES = ("admin", "teacher", "student")


def portal_headers(role, csrf=None):
    result = {"Origin": ORIGIN, "X-Jinke-Portal": role,
              "Idempotency-Key": str(uuid4())}
    if csrf:
        result["X-CSRF-Token"] = csrf
    return result


def login(browser, role, name=None, password=None):
    names = {"admin": "admin", "teacher": "teacher1", "student": "000001"}
    return browser.post(PREFIX + "/auth/login", headers=portal_headers(role), json={
        "login_name": name or names[role], "requested_portal": role,
        "password": password or (ADMIN_PASSWORD if role == "admin" else PASSWORD),
    })


def identity(browser, role):
    return browser.get(PREFIX + "/auth/me", headers=portal_headers(role))


@pytest.fixture
def shared_browser(setup):
    app, settings, admin, factory = setup
    teacher(admin, factory)
    student(admin, factory)
    # Reuse the administrator's cookie jar rather than isolated role clients.
    browser = admin.http
    identities = {}
    for role in ROLES:
        identities[role] = ok(login(browser, role))
    return app, settings, browser, identities


def test_three_roles_remain_logged_in_in_one_browser(shared_browser):
    _, settings, browser, identities = shared_browser
    for role in ROLES:
        assert ok(identity(browser, role)) == identities[role]
        cookie = next(cookie for cookie in browser.cookies.jar
                      if cookie.name == settings.session_cookie + "_" + role)
        assert cookie.path == "/" and cookie.has_nonstandard_attr("HttpOnly")
    assert settings.session_cookie not in browser.cookies
    members = ok(browser.get(PREFIX + "/admin/members", headers=portal_headers("admin")))
    assert len(members["items"]) == 3
    for role in ("teacher", "student"):
        error(browser.get(PREFIX + "/admin/members", headers=portal_headers(role)),
              403, "ROLE_FORBIDDEN")


@pytest.mark.parametrize("leaving", ROLES)
def test_logout_only_ends_the_selected_portal(shared_browser, leaving):
    _, settings, browser, identities = shared_browser
    ok(browser.post(PREFIX + "/auth/logout", json={},
                    headers=portal_headers(leaving, identities[leaving]["csrf_token"])))
    error(identity(browser, leaving), 401, "AUTH_REQUIRED")
    assert settings.session_cookie + "_" + leaving not in browser.cookies
    for role in set(ROLES) - {leaving}:
        assert ok(identity(browser, role)) == identities[role]


def test_selected_portal_requires_its_own_csrf_and_never_falls_back(shared_browser):
    _, settings, browser, identities = shared_browser
    error(browser.post(PREFIX + "/auth/logout", json={},
                       headers=portal_headers("teacher", identities["admin"]["csrf_token"])),
          403, "CSRF_REJECTED")
    assert ok(identity(browser, "teacher")) == identities["teacher"]
    browser.cookies.delete(settings.session_cookie + "_teacher")
    error(identity(browser, "teacher"), 401, "AUTH_REQUIRED")
    assert ok(identity(browser, "admin")) == identities["admin"]
    assert ok(identity(browser, "student")) == identities["student"]


def test_header_alone_cannot_turn_an_admin_cookie_into_a_teacher_session(setup):
    _, settings, admin, _ = setup
    browser = admin.http
    raw = browser.cookies.get(settings.session_cookie + "_admin")
    browser.cookies.set(settings.session_cookie + "_teacher", raw)
    error(identity(browser, "teacher"), 401)
    assert ok(identity(browser, "admin"))["role"] == "admin"


def test_ambiguous_requests_and_invalid_selector_do_not_pick_a_role(shared_browser):
    _, _, browser, identities = shared_browser
    error(browser.get(PREFIX + "/auth/me"), 401, "AUTH_PORTAL_REQUIRED")
    response = identity(browser, "owner")
    assert response.status_code in {400, 401, 403, 422}, response.text
    for role in ROLES:
        assert ok(identity(browser, role)) == identities[role]


def test_same_role_login_replaces_only_that_browser_role_session(setup):
    app, settings, admin, factory = setup
    teacher(admin, factory)
    teacher(admin, factory, name="teacher2")
    student(admin, factory)
    browser = admin.http
    identities = {role: ok(login(browser, role)) for role in ROLES}
    old_teacher = browser.cookies.get(settings.session_cookie + "_teacher")
    replacement = ok(login(browser, "teacher", "teacher2"))
    assert replacement["member_id"] != identities["teacher"]["member_id"]
    assert ok(identity(browser, "teacher")) == replacement
    for role in ("admin", "student"):
        assert ok(identity(browser, role)) == identities[role]
    with app.state.session_factory() as db:
        previous = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(old_teacher)))
        assert previous is not None and previous.revoked_at is not None


def test_password_change_revokes_only_that_accounts_portal_sessions(shared_browser):
    _, _, browser, identities = shared_browser
    new_password = "TeacherChanged123Safe"
    ok(browser.post(PREFIX + "/auth/change-password", headers=portal_headers(
        "teacher", identities["teacher"]["csrf_token"]), json={
            "current_password": PASSWORD, "new_password": new_password,
        }))
    error(identity(browser, "teacher"), 401, "AUTH_REQUIRED")
    for role in ("admin", "student"):
        assert ok(identity(browser, role)) == identities[role]
    assert ok(login(browser, "teacher", password=new_password))["member_id"] == identities["teacher"]["member_id"]


def test_legacy_cookie_is_role_checked_and_not_revoked_by_other_role_login(setup):
    app, settings, admin, factory = setup
    teacher(admin, factory)
    browser = admin.http
    old_admin = ok(identity(browser, "admin"))
    raw = browser.cookies.get(settings.session_cookie + "_admin")
    browser.cookies.clear()
    # Model the pre-upgrade browser: the same live DB session has the old name.
    browser.cookies.set(settings.session_cookie, raw)
    assert ok(identity(browser, "admin")) == old_admin
    error(identity(browser, "teacher"), 401, "AUTH_REQUIRED")
    teacher_identity = ok(login(browser, "teacher"))
    assert ok(identity(browser, "admin")) == old_admin
    assert ok(identity(browser, "teacher")) == teacher_identity
    ok(browser.post(PREFIX + "/auth/logout", json={},
                    headers=portal_headers("teacher", teacher_identity["csrf_token"])))
    assert ok(identity(browser, "admin")) == old_admin
    assert browser.cookies.get(settings.session_cookie) == raw
    with app.state.session_factory() as db:
        previous = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(raw)))
        assert previous is not None and previous.revoked_at is None


def test_replacing_a_legacy_session_revokes_only_that_role(setup):
    app, settings, admin, _ = setup
    browser = admin.http
    raw = browser.cookies.get(settings.session_cookie + "_admin")
    browser.cookies.clear()
    browser.cookies.set(settings.session_cookie, raw)
    replacement = ok(login(browser, "admin"))
    assert ok(identity(browser, "admin")) == replacement
    with app.state.session_factory() as db:
        previous = db.scalar(select(AuthSession).where(AuthSession.token_hash == digest(raw)))
        assert previous is not None and previous.revoked_at is not None


def test_self_service_registration_preserves_other_role_sessions(setup):
    app, settings, admin, _ = setup
    settings.registration_mode = "self_service"
    settings.sms_mode = "development"
    with TestClient(app, client=("127.0.0.1", 52100), cookies=admin.http.cookies) as browser:
        identities = {"admin": ok(identity(browser, "admin"))}
        for role, phone in [("teacher", "13900009081"), ("student", "13900009082")]:
            challenge = ok(browser.post(PREFIX + "/auth/registration-code",
                headers=portal_headers(role), json={"phone": phone, "role": role}))
            identities[role] = ok(browser.post(PREFIX + "/auth/register", headers=portal_headers(role), json={
                "phone": phone, "role": role, "display_name": "本机注册" + role,
                "password": PASSWORD, "challenge_id": challenge["challenge_id"],
                "code": challenge["development_code"],
            }))
        for role in ROLES:
            assert ok(identity(browser, role)) == identities[role]
        assert len(ok(browser.get(PREFIX + "/admin/members", headers=portal_headers("admin")))["items"]) == 3


def test_same_origin_page_referrer_selects_the_right_portal(shared_browser):
    _, _, browser, identities = shared_browser
    for role in ROLES:
        response = browser.get(PREFIX + "/auth/me", headers={"Referer": ORIGIN + "/" + role + "/"})
        assert ok(response) == identities[role]
    error(browser.get(PREFIX + "/auth/me", headers={"Referer": "https://foreign.invalid/admin/"}),
          401, "AUTH_PORTAL_REQUIRED")
