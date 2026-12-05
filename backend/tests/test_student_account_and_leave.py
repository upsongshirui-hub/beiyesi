"""Student self-service password change and leaving a classroom."""
from test_m1 import PASSWORD, error, ok, setup, student, teacher  # noqa: F401  (pytest fixture)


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
