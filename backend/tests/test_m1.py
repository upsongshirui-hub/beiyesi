"""M1 integration checks against isolated, file-backed SQLite databases.

These cover the real authentication, roster and approval boundary. Schema creation
is deliberately confined to tests; production uses the migration workflow.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select

from app.config import Settings
from app.main import create_app
from app.models import (
    ActivationToken,
    Base,
    Classroom,
    ClassroomJoinRequest,
    ClassroomMember,
    Tenant,
    TenantMember,
    UserAccount,
    utcnow,
)
from app.security import hash_password


ORIGIN = "http://testserver"
PASSWORD = "Member12345Safe"
ADMIN_PASSWORD = "Admin12345Safe"
PREFIX = "/api/v1"


class Client:
    def __init__(self, app):
        self.http = TestClient(app)
        self.csrf = None
        self.portal = None

    def get(self, path, *, headers=None):
        request_headers = {"X-Jinke-Portal": self.portal} if self.portal else {}
        request_headers.update(headers or {})
        return self.http.get(PREFIX + path, headers=request_headers)

    def write(self, path, body=None, *, key=None, csrf=True, origin=ORIGIN, files=None, headers=None):
        request_headers = {"Origin": origin, "Idempotency-Key": key or str(uuid4())}
        if self.portal:
            request_headers["X-Jinke-Portal"] = self.portal
        if csrf and self.csrf:
            request_headers["X-CSRF-Token"] = self.csrf
        request_headers.update(headers or {})
        options = {"files": files} if files is not None else {"json": body or {}}
        return self.http.post(PREFIX + path, headers=request_headers, **options)

    def put(self, path, body=None, *, csrf=True, origin=ORIGIN, headers=None):
        request_headers = {"Origin": origin, "Idempotency-Key": str(uuid4())}
        if self.portal:
            request_headers["X-Jinke-Portal"] = self.portal
        if csrf and self.csrf:
            request_headers["X-CSRF-Token"] = self.csrf
        request_headers.update(headers or {})
        return self.http.put(PREFIX + path, headers=request_headers, json=body or {})

    def login(self, name, portal, password=PASSWORD):
        response = self.write("/auth/login", {
            "login_name": name, "password": password, "requested_portal": portal,
        })
        assert response.status_code == 200, response.text
        # Match the real portal wrappers so a deliberate cross-role request
        # reaches authorization rather than selecting the resource's portal.
        self.portal = portal
        identity = self.get("/auth/me")
        assert identity.status_code == 200, identity.text
        self.csrf = identity.json()["csrf_token"]
        return identity.json()


@pytest.fixture
def setup(tmp_path):
    settings = Settings(
        database_url="sqlite:///" + (tmp_path / "test-m1.db").as_posix(),
        allowed_origins=[ORIGIN],
        cookie_secure=False,
        # 教材/QMD/任务存储必须落在临时目录：否则测试会读写仓库真实的
        # backend/data/materials，既让用例互相污染，也会往里堆积任务文件。
        qmd_storage_dir=str(tmp_path / "materials"),
        media_storage_dir=str(tmp_path / "media"),
        ocr_queue_dir=str(tmp_path / "ocr"),
    )
    app = create_app(settings)
    Base.metadata.create_all(app.state.engine)
    with app.state.session_factory() as db:
        db.add(Tenant(id=settings.tenant_id, name="测试学校", status="active"))
        db.flush()
        account = UserAccount(
            tenant_id=settings.tenant_id, login_name="admin",
            password_hash=hash_password(ADMIN_PASSWORD), status="active",
            must_set_password=False,
        )
        db.add(account)
        db.flush()
        db.add(TenantMember(
            tenant_id=settings.tenant_id, user_id=account.id, role="admin",
            display_name="管理员", status="active",
        ))
        db.commit()
    clients = []

    def client():
        result = Client(app)
        clients.append(result)
        return result

    admin = client()
    admin.login("admin", "admin", ADMIN_PASSWORD)
    yield app, settings, admin, client
    for item in clients:
        item.http.close()
    app.state.engine.dispose()


def ok(response, allowed=(200, 201)):
    assert response.status_code in allowed, response.text
    return response.json()


def error(response, status, code=None):
    assert response.status_code == status, response.text
    if code:
        assert response.json()["code"] == code, response.text


def members(admin):
    return ok(admin.get("/admin/members"))["items"]


def teacher(admin, factory, name="teacher1"):
    ok(admin.write("/admin/teachers", {"login_name": name, "display_name": name}))
    member = next(item for item in members(admin) if item["login_name"] == name)
    code = ok(admin.write(f"/admin/members/{member['member_id']}/activation"))["activation_code"]
    client = factory()
    ok(client.write("/auth/activate", {
        "login_name": name, "activation_code": code, "password": PASSWORD,
    }))
    client.login(name, "teacher")
    return client, member


def preview(admin, csv, *, key=None):
    return admin.write("/student-roster-imports", key=key,
                       files={"file": ("students.csv", csv.encode("utf-8-sig"), "text/csv")})


def commit(admin, batch, *, key=None):
    return admin.write(f"/student-roster-imports/{batch['import_id']}/commit",
                       {"preview_sha256": batch["preview_sha256"]}, key=key)


def student(admin, factory, number="000001", name="林同学"):
    batch = ok(preview(admin, f"学号,姓名\n{number},{name}\n"))
    result = ok(commit(admin, batch))
    member_id = result["rows"][0]["result_member_id"]
    code = ok(admin.write(f"/admin/members/{member_id}/activation"))["activation_code"]
    client = factory()
    ok(client.write("/auth/activate", {
        "login_name": number, "activation_code": code, "password": PASSWORD,
    }))
    client.login(number, "student")
    return client, member_id


def legacy_pending(app, settings, classroom, student_member_id):
    """Seed an application created before direct enrolment was enabled."""
    with app.state.session_factory() as db:
        item = ClassroomJoinRequest(tenant_id=settings.tenant_id, classroom_id=classroom['id'],
            student_member_id=student_member_id, join_code_version=classroom['join_code_version'],
            status='pending', revision_no=1)
        db.add(item)
        db.commit()
        return {'id': item.id, 'revision_no': item.revision_no, 'status': item.status}


def test_admin_provision_activation_import_and_direct_join(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    batch = ok(preview(admin, "学号,姓名\n000007,林同学\n"))
    assert batch["rows"][0]["student_number"] == "000007"
    assert not [item for item in members(admin) if item["role"] == "student"]
    imported = ok(commit(admin, batch))
    member_id = imported["rows"][0]["result_member_id"]
    account = next(item for item in members(admin) if item["member_id"] == member_id)
    assert account["login_name"] == "000007"
    assert account["status"] == "pending"

    pupil = factory()
    failed = pupil.write("/auth/login", {
        "login_name": "000007", "password": PASSWORD, "requested_portal": "student",
    })
    assert failed.status_code in (401, 403), failed.text
    activation = ok(admin.write(f"/admin/members/{member_id}/activation"))
    payload = {"login_name": "000007", "activation_code": activation["activation_code"], "password": PASSWORD}
    ok(pupil.write("/auth/activate", payload))
    # Activation sets a password; it does not silently establish a login session.
    error(pupil.get("/auth/me"), 401)
    reused = pupil.write("/auth/activate", payload)
    assert reused.status_code in (400, 409, 422), reused.text
    identity = pupil.login("000007", "student")
    assert identity["member_id"] == member_id
    assert ok(pupil.get("/student/dashboard"))["classes"] == []

    classroom = ok(instructor.write("/classrooms", {"name": "计科2401", "term": "秋季"}))
    join_key = str(uuid4())
    approved = ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}, key=join_key))
    assert approved["status"] == "approved"
    assert len(ok(pupil.get("/student/dashboard"))["classes"]) == 1
    repeated = ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}, key=join_key))
    assert repeated == approved
    already_joined = ok(pupil.write("/classroom-join-requests", {"join_code": classroom["join_code"]}))
    assert already_joined["already_member"] is True
    dashboard = ok(pupil.get("/student/dashboard"))
    assert [item["id"] for item in dashboard["classes"]] == [classroom["id"]]
    assert dashboard["courses"] == []  # M1 must not mix mock courses into real accounts.
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 1
        assert db.scalar(select(func.count()).select_from(ClassroomJoinRequest)) == 1


def test_roster_duplicate_conflict_and_idempotency_preserve_accounts(setup):
    app, _, admin, factory = setup
    teacher(admin, factory, "reserved")
    data = "学号,姓名\n000011,同学甲\n000011,同学甲\n000012,同学乙\nreserved,冒充学生\n"
    key = str(uuid4())
    batch = ok(preview(admin, data, key=key))
    assert ok(preview(admin, data, key=key)) == batch
    errors = [row["error_code"] for row in batch["rows"]]
    assert errors == ["DUPLICATE_STUDENT_NUMBER", "DUPLICATE_STUDENT_NUMBER", None, "LOGIN_NAME_CONFLICT"]
    error(preview(admin, "学号,姓名\n999999,其他人\n", key=key), 409, "IDEMPOTENCY_CONFLICT")
    error(admin.write(f"/student-roster-imports/{batch['import_id']}/commit",
                      {"preview_sha256": "0" * 64}), 409, "IMPORT_PREVIEW_CHANGED")
    commit_key = str(uuid4())
    result = ok(commit(admin, batch, key=commit_key))
    assert result["status"] == "completed_with_errors"
    assert ok(commit(admin, batch, key=commit_key)) == result
    assert result["rows"][2]["validation_status"] == "created"
    original_member_id = result["rows"][2]["result_member_id"]

    again = ok(preview(admin, "学号,姓名\n000012,同学乙\n"))
    assert again["rows"][0]["validation_status"] == "existing"
    assert ok(commit(admin, again))["rows"][0]["result_member_id"] == original_member_id
    conflict = ok(preview(admin, "学号,姓名\n000012,另一个姓名\n"))
    assert conflict["rows"][0]["error_code"] == "IDENTITY_CONFLICT"
    ok(commit(admin, conflict))
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(TenantMember).where(TenantMember.role == "student")) == 1
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 0
        assert db.get(TenantMember, original_member_id).display_name == "同学乙"


def test_csrf_origin_role_and_logout_enforcement(setup):
    _, settings, admin, factory = setup
    body = {"login_name": "badwrite", "display_name": "不应创建"}
    error(admin.write("/admin/teachers", body, csrf=False), 403, "CSRF_REJECTED")
    error(admin.write("/admin/teachers", body, origin="https://outside.example"), 403)
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    error(instructor.write("/admin/teachers", body), 403, "ROLE_FORBIDDEN")
    error(preview(instructor, "学号,姓名\n008888,学生\n"), 403, "ROLE_FORBIDDEN")
    error(pupil.get("/admin/members"), 403, "ROLE_FORBIDDEN")
    error(pupil.write("/classrooms", {"name": "伪教师班级"}), 403, "ROLE_FORBIDDEN")
    unauthorized = factory()
    mismatch = unauthorized.write("/auth/login", {
        "login_name": "000001", "password": PASSWORD, "requested_portal": "teacher",
    })
    assert mismatch.status_code in (403, 409), mismatch.text
    error(unauthorized.get("/auth/me"), 401)

    student_cookie = settings.session_cookie + "_student"
    old_cookie = pupil.http.cookies.get(student_cookie)
    assert old_cookie
    ok(pupil.write("/auth/logout"))
    error(pupil.get("/auth/me"), 401)
    pupil.http.cookies.set(student_cookie, old_cookie)
    error(pupil.get("/auth/me"), 401)  # Server revocation, not merely clearing a browser cookie.


def test_join_owner_approval_cancellation_and_stale_state(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    other_instructor, _ = teacher(admin, factory, "teacher2")
    pupil, pupil_id = student(admin, factory)
    other_pupil, _ = student(admin, factory, "000002", "另一同学")
    classroom = ok(instructor.write("/classrooms", {"name": "审核班级"}))
    pending = legacy_pending(app, settings, classroom, pupil_id)
    decision_path = f"/classroom-join-requests/{pending['id']}/decision"
    decision = {"decision": "approved", "expected_revision_no": pending["revision_no"]}
    error(other_instructor.get(f"/classrooms/{classroom['id']}/join-requests"), 404)
    error(other_instructor.write(decision_path, decision), 404)
    error(pupil.write(decision_path, decision), 403)
    error(other_pupil.write(f"/classroom-join-requests/{pending['id']}/cancel",
                            {"expected_revision_no": pending["revision_no"]}), 404)
    cancelled = ok(pupil.write(f"/classroom-join-requests/{pending['id']}/cancel",
                               {"expected_revision_no": pending["revision_no"]}))
    assert cancelled["status"] == "cancelled"
    error(instructor.write(decision_path, decision), 409, "JOIN_REQUEST_STATE_CONFLICT")
    assert ok(pupil.get("/student/dashboard"))["classes"] == []
    reapply = legacy_pending(app, settings, classroom, pupil_id)
    assert reapply["id"] != pending["id"]
    rejected = ok(instructor.write(f"/classroom-join-requests/{reapply['id']}/decision", {
        "decision": "rejected", "expected_revision_no": reapply["revision_no"], "reason": "请核对班级",
    }))
    assert rejected["status"] == "rejected"
    assert ok(pupil.get("/student/dashboard"))["classes"] == []
    final_request = legacy_pending(app, settings, classroom, pupil_id)
    final_path = f"/classroom-join-requests/{final_request['id']}/decision"
    approve_body = {"decision": "approved", "expected_revision_no": final_request["revision_no"]}
    approve_key = str(uuid4())
    approved = ok(instructor.write(final_path, approve_body, key=approve_key))
    assert approved["status"] == "approved"
    assert ok(instructor.write(final_path, approve_body, key=approve_key)) == approved
    error(instructor.write(final_path, approve_body), 409, "JOIN_REQUEST_STATE_CONFLICT")
    assert len(ok(pupil.get("/student/dashboard"))["classes"]) == 1


def test_activation_expiry_and_disabled_account_revoke_access(setup):
    app, _, admin, factory = setup
    batch = ok(preview(admin, "学号,姓名\n000099,待激活同学\n"))
    member_id = ok(commit(admin, batch))["rows"][0]["result_member_id"]
    activation = ok(admin.write(f"/admin/members/{member_id}/activation"))
    with app.state.session_factory() as db:
        token = db.scalar(select(ActivationToken).where(ActivationToken.member_id == member_id))
        token.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    pupil = factory()
    expired = pupil.write("/auth/activate", {
        "login_name": "000099", "activation_code": activation["activation_code"], "password": PASSWORD,
    })
    assert expired.status_code in (400, 409, 422), expired.text
    fresh = ok(admin.write(f"/admin/members/{member_id}/activation"))
    ok(pupil.write("/auth/activate", {
        "login_name": "000099", "activation_code": fresh["activation_code"], "password": PASSWORD,
    }))
    pupil.login("000099", "student")
    with app.state.session_factory() as db:
        member = db.get(TenantMember, member_id)
        member.user.status = "disabled"
        db.commit()
    error(pupil.get("/auth/me"), 401, "ACCOUNT_UNAVAILABLE")
    error(pupil.get("/student/dashboard"), 401, "ACCOUNT_UNAVAILABLE")


def test_cross_tenant_class_code_and_admin_member_lookup_do_not_leak(setup):
    app, _, admin, factory = setup
    from app.classes import code_hash

    pupil, _ = student(admin, factory)
    with app.state.session_factory() as db:
        tenant = Tenant(name="另一所学校", status="active")
        db.add(tenant)
        db.flush()
        account = UserAccount(tenant_id=tenant.id, login_name="foreignteacher", status="active",
                              must_set_password=False, password_hash=hash_password(PASSWORD))
        db.add(account)
        db.flush()
        member = TenantMember(tenant_id=tenant.id, user_id=account.id, role="teacher",
                              display_name="外校教师", status="active")
        db.add(member)
        db.flush()
        classroom = Classroom(tenant_id=tenant.id, teacher_member_id=member.id,
                              name="外校班级", join_code_hash=code_hash("CROSS123"), status="active")
        db.add(classroom)
        db.commit()
        foreign_member_id = member.id
    error(pupil.write("/classroom-join-requests", {"join_code": "CROSS123"}),
          422, "INVALID_JOIN_CODE")
    assert foreign_member_id not in {item["member_id"] for item in members(admin)}
    error(admin.write(f"/admin/members/{foreign_member_id}/activation"), 404)


def test_concurrent_approval_and_cancellation_have_one_winner(setup):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, pupil_id = student(admin, factory)
    classroom = ok(instructor.write("/classrooms", {"name": "并发审核班级"}))
    pending = legacy_pending(app, settings, classroom, pupil_id)
    gate = Barrier(2)

    def approve():
        gate.wait(timeout=10)
        return instructor.write(f"/classroom-join-requests/{pending['id']}/decision", {
            "decision": "approved", "expected_revision_no": pending["revision_no"],
        })

    def cancel():
        gate.wait(timeout=10)
        return pupil.write(f"/classroom-join-requests/{pending['id']}/cancel", {
            "expected_revision_no": pending["revision_no"],
        })

    # Two independent HTTP clients/connections exercise the real SQLite write lock.
    with ThreadPoolExecutor(max_workers=2) as executor:
        approving = executor.submit(approve)
        cancelling = executor.submit(cancel)
        responses = [approving.result(timeout=30), cancelling.result(timeout=30)]
    assert sorted(response.status_code for response in responses) == [200, 409]
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json()["code"] == "JOIN_REQUEST_STATE_CONFLICT"
    with app.state.session_factory() as db:
        final = db.get(ClassroomJoinRequest, pending["id"])
        assert final.status in {"approved", "cancelled"}
        assert final.revision_no == pending["revision_no"] + 1
        count = db.scalar(select(func.count()).select_from(ClassroomMember).where(
            ClassroomMember.classroom_id == classroom["id"], ClassroomMember.status == "active",
        ))
        assert count == (1 if final.status == "approved" else 0)
        assert len(ok(pupil.get("/student/dashboard"))["classes"]) == count


def test_xlsx_upload_rejects_corruption_and_numeric_student_identifiers(setup):
    _, _, admin, _ = setup
    error(admin.write("/student-roster-imports", files={
        "file": ("broken.xlsx", b"not a zip or spreadsheet", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    }), 422, "INVALID_XLSX")

    workbook = Workbook()
    workbook.active.append(["学号", "姓名"])
    workbook.active.append([123, "数字学号同学"])
    workbook.active.append(["000123", "文本学号同学"])
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    batch = ok(admin.write("/student-roster-imports", files={
        "file": ("students.xlsx", output.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    }))
    assert batch["rows"][0]["validation_status"] == "error"
    assert batch["rows"][0]["error_code"] == "STUDENT_NUMBER_MUST_BE_TEXT"
    assert batch["rows"][1]["student_number"] == "000123"
    assert batch["rows"][1]["validation_status"] == "new"
    result = ok(commit(admin, batch))
    assert result["status"] == "completed_with_errors"
    imported = [item for item in members(admin) if item["role"] == "student"]
    assert len(imported) == 1
    assert imported[0]["login_name"] == "000123"


def test_two_character_account_can_be_created_activated_and_logged_in(setup):
    _, _, admin, factory = setup
    instructor, created = teacher(admin, factory, "t1")
    current = ok(instructor.get("/auth/me"))
    assert current["login_name"] == "t1"
    assert current["member_id"] == created["member_id"]
    pupil, member_id = student(admin, factory, "01", "短学号同学")
    current = ok(pupil.get("/auth/me"))
    assert current["login_name"] == "01"
    assert current["member_id"] == member_id
