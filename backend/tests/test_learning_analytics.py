from copy import deepcopy

import pytest
from sqlalchemy import select

from app.course_publication import _import_lesson
from app.learning_analytics import percentage
from app.models import ClassroomMember, PublishedCourse, TenantMember
from test_m1 import error, ok, setup, student, teacher
from lesson_fixtures import lesson_document


@pytest.fixture
def classroom_reading(setup):
    app, settings, admin, factory = setup
    instructor, teacher_info = teacher(admin, factory)
    pupil, member_id = student(admin, factory)
    first = ok(instructor.write('/classrooms', {'name': '数经2401'}))
    second = ok(instructor.write('/classrooms', {'name': '另一个班级'}))
    for classroom in (first, second):
        ok(pupil.write('/classroom-join-requests', {'join_code': classroom['join_code']}))
    scene = 'banji:' + first['id']
    other_scene = 'banji:' + second['id']
    document = lesson_document(scene)
    document['course']['scenes'] = [scene, other_scene, 'gongkai']
    template = document['sections'][0]
    document['sections'] = []
    for number in range(1, 6):
        section = deepcopy(template)
        section.update(id=f'section{number}', title=f'小节 {number}', number=str(number))
        section['blocks'][0]['id'] = f'block{number}'
        document['sections'].append(section)
    def publish(doc):
        with app.state.session_factory() as db:
            _import_lesson(db, db.get(TenantMember, teacher_info['member_id']), doc)
            db.commit()
    publish(document)
    return dict(app=app, instructor=instructor, pupil=pupil, member_id=member_id,
                scene=scene, other_scene=other_scene, classroom=first, document=document, publish=publish,
                admin=admin, factory=factory)


def endpoint(f):
    return '/classrooms/' + f['classroom']['id'] + '/learning-analytics'


def read(f, section, scene=None, version='v1'):
    return ok(f['pupil'].write('/courses/linear/progress?scene=' + (scene or f['scene']),
                             dict(version=version, completed=f'section{section}', resume=f'block{section}')))


def test_student_writes_are_immediately_visible_to_teacher(classroom_reading):
    f = classroom_reading
    initial = ok(f['instructor'].get(endpoint(f)))
    assert initial['summary']['active_learners'] == 0
    assert initial['summary']['content_completion_rate'] == 0
    read(f, 3)
    student_progress = read(f, 4)
    result = ok(f['instructor'].get(endpoint(f)))
    row = result['items'][0]
    assert row['member_id'] == f['member_id']
    assert row['completed'] == student_progress['done'] == 2
    assert row['total'] == student_progress['total'] == 5
    assert row['percent'] == result['summary']['content_completion_rate'] == 40
    assert row['resume'] == student_progress['resume'] == 'block4'
    assert row['updated_at'] == student_progress['updated']
    assert row['current_section'] == '小节 4'
    first_record_at = row['first_record_at']
    assert first_record_at
    read(f, 5)
    assert ok(f['instructor'].get(endpoint(f)))['items'][0]['first_record_at'] == first_record_at
    assert [item['completed'] for item in result['sections']] == [0, 0, 1, 1, 0]
    assert [item['completed'] for item in row['courses'][0]['sections']] == [False, False, True, True, False]
    for section in (1, 2, 5):
        read(f, section)
    assert ok(f['instructor'].get(endpoint(f)))['summary']['finished_learners'] == 1


def test_other_class_and_public_progress_are_not_merged(classroom_reading):
    f = classroom_reading
    read(f, 1, f['other_scene'])
    read(f, 2, 'gongkai')
    result = ok(f['instructor'].get(endpoint(f)))
    assert result['items'][0]['completed'] == 0
    assert result['items'][0]['updated_at'] == ''
    read(f, 3)
    assert ok(f['instructor'].get(endpoint(f)))['items'][0]['percent'] == 20


def test_exact_current_version_and_complete_filter_catalog(classroom_reading):
    f = classroom_reading
    read(f, 1)
    newer = deepcopy(f['document'])
    newer['version'] = newer['course']['revision'] = 'v2'
    f['publish'](newer)
    # Another course still uses v1. An IN(all versions) query must not mix it with linear/v1.
    other = deepcopy(f['document'])
    other['course']['id'] = 'another'
    f['publish'](other)
    result = ok(f['instructor'].get(endpoint(f)))
    assert result['items'][0]['completed'] == 0
    assert result['items'][0]['has_previous_version'] is True
    read(f, 2, version='v2')
    result = ok(f['instructor'].get(endpoint(f) + '?course_id=linear'))
    assert len(result['courses']) == 2
    assert result['items'][0]['percent'] == 20
    assert result['items'][0]['total'] == 5
    assert result['items'][0]['courses'][0]['version'] == 'v2'


def test_section_filter_and_roster_denominators(classroom_reading):
    f = classroom_reading
    second_pupil, second_id = student(f['admin'], f['factory'], number='000002', name='第二位学生')
    ok(second_pupil.write('/classroom-join-requests', {'join_code': f['classroom']['join_code']}))
    read(f, 2)
    result = ok(f['instructor'].get(endpoint(f)))
    assert result['summary']['content_completion_rate'] == 10
    assert result['summary']['total_sections'] == 10
    section = ok(f['instructor'].get(endpoint(f) + '?course_id=linear&section_id=section2'))
    assert section['summary']['content_completion_rate'] == 50
    assert section['summary']['active_learners'] == 1
    assert section['summary']['finished_learners'] == 1
    assert section['sections'][0]['completed'] == 1
    unstarted = ok(f['instructor'].get(endpoint(f) + '?course_id=linear&section_id=section3'))
    assert unstarted['summary']['active_learners'] == 0
    # A saved resume in another section is not evidence of activity in this one.
    assert unstarted['items'][0]['current_section'] == ''
    assert unstarted['items'][0]['updated_at'] == ''
    assert unstarted['items'][0]['first_record_at'] == ''
    with f['app'].state.session_factory() as db:
        membership = db.scalar(select(ClassroomMember).where(ClassroomMember.member_id == second_id))
        membership.status = 'removed'
        db.commit()
    assert ok(f['instructor'].get(endpoint(f)))['summary']['members'] == 1


def test_ownership_and_invalid_filters(classroom_reading):
    f = classroom_reading
    other_teacher, _ = teacher(f['admin'], f['factory'], name='teacher2')
    error(f['pupil'].get(endpoint(f)), 403)
    error(other_teacher.get(endpoint(f)), 404)
    error(f['instructor'].get(endpoint(f) + '?course_id=absent'), 404, 'ANALYTICS_COURSE_NOT_FOUND')
    error(f['instructor'].get(endpoint(f) + '?section_id=section1'), 404, 'ANALYTICS_SECTION_NOT_FOUND')
    error(f['instructor'].get(endpoint(f) + '?course_id=linear&section_id=absent'), 404)
    with f['app'].state.session_factory() as db:
        course = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == 'linear'))
        course.status = 'withdrawn'
        db.commit()
    result = ok(f['instructor'].get(endpoint(f)))
    assert result['courses'] == []
    assert result['summary']['content_completion_rate'] is None
    assert result['items'][0]['total'] == 0


def test_empty_class_and_public_only_course(classroom_reading):
    f = classroom_reading
    empty = ok(f['instructor'].write('/classrooms', {'name': '空班'}))
    public = deepcopy(f['document'])
    public['course'].update(id='public', scenes=['gongkai'])
    f['publish'](public)
    result = ok(f['instructor'].get('/classrooms/' + empty['id'] + '/learning-analytics'))
    assert result['courses'] == result['items'] == result['sections'] == []
    assert result['summary']['members'] == 0
    assert result['summary']['content_completion_rate'] is None
    assert len(ok(f['instructor'].get(endpoint(f)))['courses']) == 1


def test_percentage_matches_student_rounding():
    assert percentage(1, 8) == 13
    assert percentage(1, 3) == 33
    assert percentage(2, 3) == 67
    assert percentage(0, 0) == 0
