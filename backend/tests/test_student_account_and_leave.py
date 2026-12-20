"""Student self-service password change and leaving a classroom."""
from uuid import uuid4

from test_m1 import ORIGIN, PASSWORD, PREFIX, error, ok, setup, student, teacher  # noqa: F401  (pytest fixture)


def test_student_change_password_and_relogin(setup):
    _, _, admin, factory = setup
    pupil, _ = student(admin, factory, "000201", "李华")

    # Wrong current password is rejected without revoking session
    error(pupil.write("/auth/change-password", {
        "current_password": "WrongPassword99",
        "new_password": "NewSafePass99",
    }), 400, "CURRENT_PASSWORD_INVALID")
    ok(pupil.get("/auth/me"))

    # Weak new password is rejected
    error(pupil.write("/auth/change-password", {
        "current_password": PASSWORD,
        "new_password": "onlyletters",
    }), 422, "WEAK_PASSWORD")

    # Valid change updates credential, revokes old session, and allows relogin
    changed = ok(pupil.write("/auth/change-password", {
        "current_password": PASSWORD,
        "new_password": "NewSafePass99",
    }))
    assert "重新登录" in changed["message"]
    error(pupil.get("/auth/me"), 401)

    fresh = factory()
    error(fresh.write("/auth/login", {
        "login_name": "000201",
        "password": PASSWORD,
        "requested_portal": "student",
    }), 401, "INVALID_CREDENTIALS")
    fresh.login("000201", "student", "NewSafePass99")
    assert ok(fresh.get("/auth/me"))["display_name"] == "李华"


def test_student_leave_classroom_and_rejoin(setup):
    _, _, admin, factory = setup
    instructor, _ = teacher(admin, factory, "t_leave")
    pupil, _ = student(admin, factory, "000202", "张敏")
    room = ok(instructor.write("/classrooms", {"name": "微观经济学", "term": "2026 秋"}))

    # Cannot leave before joining
    error(pupil.write(f"/student/classrooms/{room['id']}/leave", {}), 404, "CLASSROOM_MEMBERSHIP_NOT_FOUND")

    # Join with class code
    ok(pupil.write("/classroom-join-requests", {"join_code": room["join_code"]}))
    assert len(ok(pupil.get("/student/dashboard"))["classes"]) == 1
    assert len(ok(instructor.get(f"/classrooms/{room['id']}/members"))["items"]) == 1

    # Teacher cannot call student leave endpoint
    error(instructor.write(f"/student/classrooms/{room['id']}/leave", {}), 403)

    # Leave classroom (idempotent repeat with same key returns same result)
    left = ok(pupil.write(f"/student/classrooms/{room['id']}/leave", {}, key="leave-micro-1"))
    assert left["status"] == "left" and left["classroom_name"] == "微观经济学"
    left_again = ok(pupil.write(f"/student/classrooms/{room['id']}/leave", {}, key="leave-micro-1"))
    assert left_again == left

    # Removed from active student dashboard and teacher active roster
    assert ok(pupil.get("/student/dashboard"))["classes"] == []
    assert ok(instructor.get(f"/classrooms/{room['id']}/members"))["items"] == []

    # Second distinct leave attempt returns 404
    error(pupil.write(f"/student/classrooms/{room['id']}/leave", {}), 404, "CLASSROOM_MEMBERSHIP_NOT_FOUND")

    # Can rejoin later with valid join code
    rejoined = ok(pupil.write("/classroom-join-requests", {"join_code": room["join_code"]}))
    assert rejoined["status"] == "approved" and rejoined["already_member"] is False
    assert len(ok(pupil.get("/student/dashboard"))["classes"]) == 1
    assert len(ok(instructor.get(f"/classrooms/{room['id']}/members"))["items"]) == 1


def _delete(client, path, *, key=None):
    headers = {"Origin": ORIGIN, "Idempotency-Key": key or str(uuid4())}
    if client.csrf:
        headers["X-CSRF-Token"] = client.csrf
    return client.http.delete(PREFIX + path, headers=headers)


def test_teacher_delete_classroom(setup):
    _, _, admin, factory = setup
    owner, _ = teacher(admin, factory, "t_del_owner")
    other, _ = teacher(admin, factory, "t_del_other")
    pupil, _ = student(admin, factory, "000203", "王芳")

    room = ok(owner.write("/classrooms", {"name": "计量经济学实验班", "term": "2026 秋"}))
    ok(pupil.write("/classroom-join-requests", {"join_code": room["join_code"]}))
    assert len(ok(owner.get("/classrooms"))["items"]) == 1
    assert len(ok(pupil.get("/student/dashboard"))["classes"]) == 1

    # Student cannot delete a classroom; another teacher cannot delete someone else's classroom
    error(_delete(pupil, f"/classrooms/{room['id']}"), 403, "ROLE_FORBIDDEN")
    error(_delete(other, f"/classrooms/{room['id']}"), 404, "CLASSROOM_NOT_FOUND")

    # Owner deletes classroom (idempotent repeat with same key returns same payload)
    deleted = ok(_delete(owner, f"/classrooms/{room['id']}", key="delete-room-1"))
    assert deleted == {"classroom_id": room["id"], "classroom_name": "计量经济学实验班", "status": "deleted"}
    assert ok(_delete(owner, f"/classrooms/{room['id']}", key="delete-room-1")) == deleted

    # Disappears from teacher list and student dashboard; join code and further management are rejected
    assert ok(owner.get("/classrooms"))["items"] == []
    assert ok(pupil.get("/student/dashboard"))["classes"] == []
    error(pupil.write("/classroom-join-requests", {"join_code": room["join_code"]}), 422, "INVALID_JOIN_CODE")
    error(owner.get(f"/classrooms/{room['id']}/members"), 404, "CLASSROOM_NOT_FOUND")
    error(_delete(owner, f"/classrooms/{room['id']}"), 404, "CLASSROOM_NOT_FOUND")
