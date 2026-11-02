"""Administrator account actions through real APIs and disposable SQLite data."""
from io import BytesIO
from uuid import uuid4

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.models import AuditLog, AuthSession, ClassroomMember, Tenant, TenantMember, UserAccount
from app.security import hash_password
from test_m1 import (ADMIN_PASSWORD, PASSWORD, error, members, ok, setup, student, teacher)


def create_student(admin, number="001001", name="测试学生", **options):
    return admin.write("/admin/students", {"student_number": number, "display_name": name}, **options)


def test_single_student_is_pending_idempotent_and_never_enrolled(setup):
    app, _, admin, _ = setup
    key = str(uuid4())
    response = create_student(admin, "Ab_001", "  林同学  ", key=key)
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["login_name"] == "ab_001"
    assert created["student_number"] == "Ab_001"
    assert created["display_name"] == "林同学" and created["status"] == "pending"
    assert ok(create_student(admin, "Ab_001", "  林同学  ", key=key)) == created
    error(create_student(admin, "Ab_002", key=key), 409, "IDEMPOTENCY_CONFLICT")
    error(create_student(admin, "Ab_001"), 409, "STUDENT_NUMBER_EXISTS")
    error(create_student(admin, "ab_001"), 409, "LOGIN_NAME_EXISTS")
    with app.state.session_factory() as db:
        member = db.get(TenantMember, created["member_id"])
        assert member.id == created["id"] and member.user_id == created["user_id"]
        assert member.provisioning_source == "admin_created" and member.status == "active"
        assert member.user.password_hash is None and member.user.must_set_password
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 0
        logs = list(db.scalars(select(AuditLog).where(AuditLog.action == "student.created")))
        assert len(logs) == 1 and logs[0].target_id == member.id


@pytest.mark.parametrize("data", [
    {"student_number": "x", "display_name": "学生"},
    {"student_number": "001001", "display_name": "   "},
    {"student_number": "bad id", "display_name": "学生"},
    {"student_number": "001001", "display_name": "学生", "role": "admin"},
])
def test_single_student_rejects_invalid_identity_and_extra_permissions(setup, data):
    _, _, admin, _ = setup
    error(admin.write("/admin/students", data), 422)
    assert len(members(admin)) == 1


def test_template_is_downloadable_and_keeps_leading_zero_student_numbers(setup):
    _, _, admin, _ = setup
    response = admin.get("/admin/student-roster-template")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="student-roster-template.xlsx"' in response.headers["content-disposition"]
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    try:
        rows = list(workbook.active.iter_rows())
        assert [cell.value for cell in rows[0]] == ["学号", "姓名"]
        assert rows[1][0].value == "001001" and rows[1][0].number_format == "@"
    finally:
        workbook.close()
    batch = ok(admin.write("/student-roster-imports", files={
        "file": ("students.xlsx", response.content, response.headers["content-type"]),
    }))
    assert [row["student_number"] for row in batch["rows"]] == ["001001", "001002"]
    assert batch["summary"] == {"new": 2}


def test_member_filters_combine_role_status_and_literal_search(setup):
    _, _, admin, factory = setup
    _, instructor = teacher(admin, factory)
    created = ok(create_student(admin, "Ab_012", "查询同学"))
    assert [item["id"] for item in ok(admin.get("/admin/members?role=student&status=pending&q=查询"))["items"]] == [created["id"]]
    assert [item["id"] for item in ok(admin.get("/admin/members?q=AB_012"))["items"]] == [created["id"]]
    assert [item["id"] for item in ok(admin.get("/admin/members?role=teacher&status=active"))["items"]] == [instructor["id"]]
    assert ok(admin.get("/admin/members?q=%25"))["items"] == []
    assert [item["id"] for item in ok(admin.get("/admin/members?q=_"))["items"]] == [created["id"]]
    error(admin.get("/admin/members?role=owner"), 422, "INVALID_ROLE")
    error(admin.get("/admin/members?status=removed"), 422, "INVALID_STATUS")
    error(admin.get("/admin/members?q=" + "a" * 81), 422, "QUERY_TOO_LONG")


@pytest.mark.parametrize("role", ["teacher", "student"])
def test_disabling_revokes_all_sessions_and_enabling_keeps_identity_and_password(setup, role):
    app, settings, admin, factory = setup
    if role == "teacher":
        client, created = teacher(admin, factory)
        member_id, login_name = created["member_id"], created["login_name"]
    else:
        client, member_id = student(admin, factory)
        login_name = "000001"
    second = factory()
    second.login(login_name, role)
    with app.state.session_factory() as db:
        member = db.get(TenantMember, member_id)
        user_id, password_hash = member.user_id, member.user.password_hash
    path = f"/admin/members/{member_id}/status"
    key = str(uuid4())
    disabled = ok(admin.write(path, {"status": "disabled"}, key=key))
    assert disabled["status"] == "disabled"
    assert ok(admin.write(path, {"status": "disabled"}, key=key)) == disabled
    for existing in [client, second]:
        error(existing.get("/auth/me"), 401, "AUTH_REQUIRED")
    error(factory().write("/auth/login", {"login_name": login_name, "password": PASSWORD,
                                        "requested_portal": role}), 401, "INVALID_CREDENTIALS")
    with app.state.session_factory() as db:
        sessions = list(db.scalars(select(AuthSession).where(AuthSession.member_id == member_id)))
        assert len(sessions) >= 2 and all(session.revoked_at for session in sessions)
        assert db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.action == "member.status_changed", AuditLog.target_id == member_id)) == 1
    enabled = ok(admin.write(path, {"status": "active"}))
    assert enabled["status"] == "active" and enabled["user_id"] == user_id
    error(client.get("/auth/me"), 401, "AUTH_REQUIRED")
    assert factory().login(login_name, role)["member_id"] == member_id
    with app.state.session_factory() as db:
        member = db.get(TenantMember, member_id)
        assert member.user_id == user_id and member.user.password_hash == password_hash
        assert member.tenant_id == settings.tenant_id and member.role == role


def test_unactivated_account_reenable_restores_invitation_then_requires_activation(setup):
    _, _, admin, factory = setup
    created = ok(create_student(admin))
    path = f"/admin/members/{created['member_id']}/status"
    error(admin.write(path, {"status": "active"}), 409, "ACCOUNT_ACTIVATION_REQUIRED")
    assert ok(admin.write(path, {"status": "disabled"}))["status"] == "disabled"
    error(admin.write(f"/admin/members/{created['member_id']}/activation"), 409, "ACCOUNT_UNAVAILABLE")
    assert ok(admin.write(path, {"status": "active"}))["status"] == "pending"
    client = factory()
    error(client.write("/auth/login", {"login_name": "001001", "password": PASSWORD,
                                       "requested_portal": "student"}), 401, "INVALID_CREDENTIALS")
    activation = ok(admin.write(f"/admin/members/{created['member_id']}/activation"))
    ok(client.write("/auth/activate", {"login_name": "001001", "password": PASSWORD,
                                      "activation_code": activation["activation_code"]}))
    assert client.login("001001", "student")["member_id"] == created["member_id"]


def test_admin_boundaries_cover_csrf_origin_idempotency_and_roles(setup):
    _, _, admin, factory = setup
    instructor, instructor_member = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    admin_member = next(item for item in members(admin) if item["role"] == "admin")
    error(admin.write(f"/admin/members/{admin_member['id']}/status", {"status": "disabled"}),
          403, "ADMIN_STATUS_FORBIDDEN")
    status_path = f"/admin/members/{instructor_member['id']}/status"
    for path, data in [("/admin/students", {"student_number": "002002", "display_name": "学生"}),
                       (status_path, {"status": "disabled"})]:
        error(admin.write(path, data, csrf=False), 403, "CSRF_REJECTED")
        error(admin.write(path, data, origin="https://untrusted.invalid"), 403, "ORIGIN_REJECTED")
        error(admin.write(path, data, key="short"), 400, "IDEMPOTENCY_KEY_REQUIRED")
        for client in [instructor, pupil]:
            error(client.write(path, data), 403, "ROLE_FORBIDDEN")
    for client in [instructor, pupil]:
        for path in ["/admin/members", "/admin/student-roster-template", "/admin/audit-logs"]:
            error(client.get(path), 403, "ROLE_FORBIDDEN")
    error(factory().get("/admin/audit-logs"), 401, "AUTH_REQUIRED")


def test_cross_tenant_members_and_audits_are_hidden_and_audits_exclude_secrets(setup):
    app, _, admin, _ = setup
    created = ok(create_student(admin))
    activation = ok(admin.write(f"/admin/members/{created['id']}/activation"))
    with app.state.session_factory() as db:
        tenant = Tenant(name="隔离学校")
        db.add(tenant)
        db.flush()
        user = UserAccount(tenant_id=tenant.id, login_name="foreign_teacher", status="active",
                           must_set_password=False, password_hash=hash_password(PASSWORD))
        db.add(user)
        db.flush()
        member = TenantMember(tenant_id=tenant.id, user_id=user.id, role="teacher", display_name="外校教师")
        db.add(member)
        db.flush()
        db.add(AuditLog(tenant_id=tenant.id, actor_member_id=member.id, action="foreign.secret",
                        target_type="tenant_member", target_id=member.id))
        db.commit()
        foreign_id = member.id
    assert foreign_id not in {item["id"] for item in members(admin)}
    assert ok(admin.get("/admin/members?q=foreign"))["items"] == []
    error(admin.write(f"/admin/members/{foreign_id}/status", {"status": "disabled"}), 404, "MEMBER_NOT_FOUND")
    response = admin.get("/admin/audit-logs")
    rows = ok(response)["items"]
    assert any(row["action"] == "student.created" and row["actor_name"] == "管理员" for row in rows)
    assert all(row["action"] != "foreign.secret" for row in rows)
    assert all(set(row) == {"id", "action", "target_type", "target_id", "actor_member_id", "actor_name", "created_at"} for row in rows)
    assert activation["activation_code"] not in response.text
    assert PASSWORD not in response.text and ADMIN_PASSWORD not in response.text
