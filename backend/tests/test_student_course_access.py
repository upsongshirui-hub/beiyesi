"""保留原助教测试中的发布、课程入口与阅读进度回归。"""
from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core import AppError
from app.course_publication import _import_lesson
from app.models import ReadingProgress, TenantMember
from lesson_fixtures import lesson_document
from test_m1 import error, ok, setup, student, teacher  # noqa: F401


@pytest.fixture
def published(setup):  # noqa: F811
    app, _, admin, factory = setup
    instructor, teacher_info = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '数学班'}))
    ok(pupil.write('/classroom-join-requests', {'join_code': classroom['join_code']}))
    scene = 'banji:' + classroom['id']
    with app.state.session_factory() as db:
        _import_lesson(db, db.get(TenantMember, teacher_info['member_id']), lesson_document(scene))
        db.commit()
    return app, pupil, scene, teacher_info


def test_real_student_routes_and_progress(published):
    app, pupil, scene, _ = published
    path = '/courses/linear'
    dashboard = ok(pupil.get('/student/dashboard'))
    assert dashboard['courses'][0]['id'] == 'linear'
    assert dashboard['classes'][0]['courses'] == ['linear']
    assert ok(pupil.get(path + '/content?scene=' + scene))['version'] == 'v1'
    key = str(uuid4())
    progress = {'version': 'v1', 'completed': 'section1', 'resume': 'block1'}
    first = ok(pupil.write(path + '/progress?scene=' + scene, progress, key=key))
    assert ok(pupil.write(path + '/progress?scene=' + scene, progress, key=key)) == first
    assert first['completed'] == ['section1']
    assert first['done'] == first['total'] == 1
    assert first['labTotal'] == first['assessmentTotal'] == 0
    assert not any(dashboard['courses'][0]['capabilities'].values())
    assert ok(pupil.get(path + '/progress?scene=' + scene))['resume'] == 'block1'
    refreshed = ok(pupil.get('/student/dashboard'))
    assert refreshed['recent'][0]['courseId'] == 'linear'
    assert refreshed['recent'][0]['scene'] == scene
    with app.state.session_factory() as db:
        assert len(list(db.scalars(select(ReadingProgress)))) == 1


def test_publication_validation_and_version_isolation(published):
    app, pupil, scene, teacher_info = published
    invalid = lesson_document(scene)
    invalid['sections'][0]['blocks'].append(deepcopy(invalid['sections'][0]['blocks'][0]))
    with app.state.session_factory() as db:
        actor = db.get(TenantMember, teacher_info['member_id'])
        with pytest.raises(AppError):
            _import_lesson(db, actor, invalid)
        modified = lesson_document(scene)
        modified['sections'][0]['blocks'][0]['text'] = '更新的内容'
        with pytest.raises(AppError) as failure:
            _import_lesson(db, actor, modified)
        assert failure.value.code == 'IMMUTABLE_VERSION'
        modified['version'] = modified['course']['revision'] = 'v2'
        _import_lesson(db, actor, modified)
        db.commit()
    error(pupil.get('/courses/linear/content?scene=' + scene + '&version=v1'), 409)
    assert ok(pupil.get('/courses/linear/progress?scene=' + scene + '&version=v2'))['completed'] == []
    with app.state.session_factory() as db:
        actor = db.get(TenantMember, teacher_info['member_id'])
        with pytest.raises(AppError) as failure:
            _import_lesson(db, actor, lesson_document(scene))
        assert failure.value.code == 'REUSED_VERSION'


def test_offline_resume_cannot_overwrite_newer_position_or_other_member(published):
    _, pupil, scene, _ = published
    path = '/courses/linear/progress?scene=' + scene
    user = ok(pupil.get('/auth/me'))
    body = dict(version='v1', memberId=user['member_id'], expectedResume='', resume='block1')
    error(pupil.write(path, {**body, 'memberId': str(uuid4())}), 403)
    error(pupil.write(path, {**body, 'expectedResume': 'previous_block'}), 412)
    assert not ok(pupil.get(path))['updated']
    first = ok(pupil.write(path, body))
    assert first['resume'] == 'block1'
    assert ok(pupil.write(path, body)) == first  # a second tab does not bump the recent date
    mark = dict(version='v1', memberId=user['member_id'], completed='section1')
    result = ok(pupil.write(path, mark))
    assert result['resume'] == first['resume'] and result['done'] == 1
    assert ok(pupil.write(path, mark)) == result
    error(pupil.write(path, {**mark, 'completed': 'other'}), 422)
    error(pupil.write(path, {**body, 'resume': 'other'}), 422)
    assert ok(pupil.get(path)) == result
