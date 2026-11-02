"""Direct code enrolment against isolated, file-backed databases."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.models import AuditLog, Classroom, ClassroomJoinRequest, ClassroomMember, TenantMember, utcnow
from test_m1 import error, ok, setup, student, teacher  # shared isolated HTTP fixture


def test_valid_code_immediately_joins_and_retries_preserve_membership(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, member_id = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '数据分析课堂'}))
    key = str(uuid4())
    payload = {'join_code': classroom['join_code'].lower()}
    joined = ok(pupil.write('/classroom-join-requests', payload, key=key))
    assert joined['status'] == 'approved'
    assert joined['already_member'] is False
    assert ok(pupil.write('/classroom-join-requests', payload, key=key)) == joined
    with app.state.session_factory() as db:
        membership = db.scalar(select(ClassroomMember))
        original = (membership.id, membership.joined_at, membership.approved_join_request_id)
        assert db.get(ClassroomJoinRequest, joined['id']).reviewer_member_id is None
    again = ok(pupil.write('/classroom-join-requests', payload))
    assert again['already_member'] is True
    dashboard = ok(pupil.get('/student/dashboard'))
    assert [item['id'] for item in dashboard['classes']] == [classroom['id']]
    assert dashboard['classes'][0]['members'] == 1
    assert dashboard['courses'] == []
    assert ok(instructor.get('/classrooms'))['items'][0]['pending_count'] == 0
    listed = ok(instructor.get(f"/classrooms/{classroom['id']}/members"))['items']
    assert len(listed) == 1 and listed[0]['member_id'] == member_id
    with app.state.session_factory() as db:
        membership = db.scalar(select(ClassroomMember))
        assert (membership.id, membership.joined_at, membership.approved_join_request_id) == original
        assert db.scalar(select(func.count()).select_from(ClassroomJoinRequest)) == 1
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == 'classroom.joined_with_code')) == 1
    error(instructor.write(f"/classroom-join-requests/{joined['id']}/decision", {
        'decision': 'rejected', 'expected_revision_no': joined['revision_no'],
    }), 409, 'JOIN_REQUEST_STATE_CONFLICT')


@pytest.mark.parametrize('old_status', ['pending', 'rejected', 'cancelled'])
def test_current_code_resolves_pending_but_preserves_other_historical_requests(setup, old_status):
    app, settings, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, member_id = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '原有申请课堂'}))
    with app.state.session_factory() as db:
        previous = ClassroomJoinRequest(tenant_id=settings.tenant_id, classroom_id=classroom['id'],
            student_member_id=member_id, join_code_version=classroom['join_code_version'],
            status=old_status, revision_no=3)
        db.add(previous)
        db.commit()
        previous_id = previous.id
    new_code = ok(instructor.write(f"/classrooms/{classroom['id']}/join-code"))['join_code']
    joined = ok(pupil.write('/classroom-join-requests', {'join_code': new_code}))
    assert joined['status'] == 'approved'
    with app.state.session_factory() as db:
        previous = db.get(ClassroomJoinRequest, previous_id)
        final = db.get(ClassroomJoinRequest, joined['id'])
        assert final.join_code_version == 2
        assert final.decided_at is not None
        assert final.reviewer_member_id is None
        if old_status == 'pending':
            assert joined['id'] == previous_id
            assert joined['revision_no'] == 4
        else:
            assert joined['id'] != previous_id
            assert previous.status == old_status
            assert previous.revision_no == 3
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 1


def test_invalid_expired_rotated_and_inactive_codes_never_create_members(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '代码验证课堂'}))
    path = '/classroom-join-requests'
    error(pupil.write(path, {'join_code': 'ZZZZZZZZ'}), 422, 'INVALID_JOIN_CODE')
    replacement = ok(instructor.write(f"/classrooms/{classroom['id']}/join-code"))
    error(pupil.write(path, {'join_code': classroom['join_code']}), 422, 'INVALID_JOIN_CODE')
    with app.state.session_factory() as db:
        db.get(Classroom, classroom['id']).join_code_expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    error(pupil.write(path, {'join_code': replacement['join_code']}), 422, 'INVALID_JOIN_CODE')
    with app.state.session_factory() as db:
        item = db.get(Classroom, classroom['id'])
        item.join_code_expires_at = utcnow() + timedelta(days=1)
        item.status = 'archived'
        db.commit()
    error(pupil.write(path, {'join_code': replacement['join_code']}), 422, 'INVALID_JOIN_CODE')
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 0
        assert db.scalar(select(func.count()).select_from(ClassroomJoinRequest)) == 0


def test_join_and_roster_obey_role_owner_and_optional_student_number(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    other, _ = teacher(admin, factory, 'teacher2')
    pupil, member_id = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '真实名单课堂'}))
    payload = {'join_code': classroom['join_code']}
    error(factory().write('/classroom-join-requests', payload), 401)
    error(instructor.write('/classroom-join-requests', payload), 403, 'ROLE_FORBIDDEN')
    error(admin.write('/classroom-join-requests', payload), 403, 'ROLE_FORBIDDEN')
    with app.state.session_factory() as db:
        db.get(TenantMember, member_id).student_number = None
        db.commit()
    ok(pupil.write('/classroom-join-requests', payload))
    path = f"/classrooms/{classroom['id']}/members"
    error(pupil.get(path), 403, 'ROLE_FORBIDDEN')
    error(other.get(path), 404, 'CLASSROOM_NOT_FOUND')
    members = ok(instructor.get(path))['items']
    assert members[0]['student_number'] is None
    assert set(members[0]) == {'member_id', 'display_name', 'student_number', 'joined_at'}
    requests = ok(instructor.get(f"/classrooms/{classroom['id']}/join-requests"))['items']
    assert requests[0]['student_number'] is None


@pytest.mark.parametrize('same_key', [False, True])
def test_concurrent_code_entry_creates_one_member_and_one_approval(setup, same_key):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    second_session = factory()
    second_session.login('000001', 'student')
    classroom = ok(instructor.write('/classrooms', {'name': '并发入班课堂'}))
    gate = Barrier(2)
    key = str(uuid4())

    def join(client):
        gate.wait(timeout=10)
        return client.write('/classroom-join-requests', {'join_code': classroom['join_code']},
            key=key if same_key else None)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(join, client) for client in (pupil, second_session)]
        results = [ok(future.result(timeout=30)) for future in futures]
    assert all(result['status'] == 'approved' for result in results)
    if same_key:
        assert results[0] == results[1]
    else:
        assert sorted(result['already_member'] for result in results) == [False, True]
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 1
        assert db.scalar(select(func.count()).select_from(ClassroomJoinRequest)) == 1


def test_rejoining_after_leaving_reuses_member_row_without_overwriting_old_approval(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '重新加入课堂'}))
    payload = {'join_code': classroom['join_code']}
    first = ok(pupil.write('/classroom-join-requests', payload))
    with app.state.session_factory() as db:
        membership = db.scalar(select(ClassroomMember))
        membership_id = membership.id
        membership.status = 'left'
        membership.ended_at = utcnow()
        db.commit()
    second = ok(pupil.write('/classroom-join-requests', payload))
    assert second['id'] != first['id']
    assert second['already_member'] is False
    with app.state.session_factory() as db:
        membership = db.get(ClassroomMember, membership_id)
        assert membership.status == 'active'
        assert membership.ended_at is None
        assert membership.approved_join_request_id == second['id']
        assert db.get(ClassroomJoinRequest, first['id']).status == 'approved'
        assert db.scalar(select(func.count()).select_from(ClassroomMember)) == 1
