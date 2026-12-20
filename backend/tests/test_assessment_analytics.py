"""Server-graded assessment publication, replay, concurrency and teacher analytics."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, inspect, select

from app.course_publication import _import_lesson
from app.models import (AssessmentSubmission, PublishedAssessmentItem, PublishedCourse,
                        TenantMember)
from lesson_fixtures import lesson_document
from test_m1 import error, ok, setup, student, teacher  # noqa: F401


SECRET_FIELDS = {'answer', 'answer_index', 'correct_index', 'answer_key',
                 'correct_answer', 'explanation', 'analysis'}


def base_document(scenes, *, course_id='course-a', version='v1', title='课程甲',
                  two_sections=False):
    document = lesson_document(scenes[0])
    document['course'].update(id=course_id, title=title, revision=version, scenes=list(scenes))
    document['version'] = version
    sections = [dict(id='section1', number='1', title='斜率概念', summary='', minutes=3,
                     blocks=[dict(id='block1', type='text', text='斜率表示变化率。')])]
    if two_sections:
        sections.append(dict(id='section2', number='2', title='截距概念', summary='', minutes=3,
                             blocks=[dict(id='block2', type='text', text='截距是起点。')]))
    document['sections'] = sections
    document['interactive'] = dict(
        chapterTitle=title, courseTitle=title, sourceDocumentId='src-' + course_id,
        blocks=[], prerequisiteBlocks=[], resources=[], learningObjectives=[],
        reviewRequired=False, sectionAnchors={}, narrations=[],
    )
    return document


def quiz_document(ctx, *, course_id='course-a', version='v1', title='自测课程'):
    document = base_document([ctx['scene']], course_id=course_id, version=version, title=title)
    document['interactive']['resources'] = [{
        'id': 'quiz-main', 'type': 'quiz', 'section_id': 'section1',
        'questions': [
            {'id': 'q1', 'question': '问题一', 'options': ['选项A', '选项B'],
             'answer': 'B', 'explanation': '解析一', 'knowledge_point': '斜率'},
            {'id': 'q2', 'question': '问题二', 'options': ['a', 'b', 'c'],
             'correct_index': 1, 'explanation': '解析二', 'knowledge_point': '斜率'},
        ],
    }]
    return document


def publish(ctx, document):
    with ctx['app'].state.session_factory() as db:
        _import_lesson(db, db.get(TenantMember, ctx['teacher_id']), document)
        db.commit()


def add_student(ctx, number, name, classroom=None):
    client, member_id = student(ctx['admin'], ctx['factory'], number=number, name=name)
    room = classroom or ctx['classroom']
    ok(client.write('/classroom-join-requests', {'join_code': room['join_code']}))
    return client, member_id


def events(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


@pytest.fixture
def ctx(setup):  # noqa: F811
    app, _, admin, factory = setup
    instructor, info = teacher(admin, factory)
    classroom = ok(instructor.write('/classrooms', {'name': '计量2401', 'term': '秋季'}))
    other_class = ok(instructor.write('/classrooms', {'name': '统计2401', 'term': '秋季'}))
    pupil, pupil_id = student(admin, factory, number='101001', name='甲同学')
    ok(pupil.write('/classroom-join-requests', {'join_code': classroom['join_code']}))
    return dict(
        app=app, admin=admin, factory=factory, teacher=instructor,
        teacher_id=info['member_id'], classroom=classroom, other_class=other_class,
        scene='banji:' + classroom['id'], other_scene='banji:' + other_class['id'],
        pupil=pupil, pupil_id=pupil_id,
    )


def test_real_alembic_upgrade_creates_assessment_tables(tmp_path, monkeypatch):
    database_url = 'sqlite:///' + (tmp_path / 'assessment-migration.db').as_posix()
    monkeypatch.setenv('DATABASE_URL', database_url)
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(config, 'head')
    engine = create_engine(database_url)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {'published_assessment_item', 'assessment_submission'} <= tables

    item_columns = {column['name']: column for column in
                    inspector.get_columns('published_assessment_item')}
    submission_columns = {column['name']: column for column in
                          inspector.get_columns('assessment_submission')}
    assert {'tenant_id', 'course_id', 'version', 'question_id', 'section_id',
            'resource_index', 'question_index', 'knowledge_point', 'knowledge_point_source',
            'options_json', 'correct_index', 'explanation'} <= set(item_columns)
    assert {'member_id', 'scene', 'attempt_no', 'selected_index', 'is_correct',
            'graded_by', 'client_event_id'} <= set(submission_columns)
    assert item_columns['correct_index']['nullable'] is False
    assert submission_columns['is_correct']['nullable'] is False

    item_uniques = {tuple(row['column_names']) for row in
                    inspector.get_unique_constraints('published_assessment_item')}
    assert ('tenant_id', 'course_id', 'version', 'question_id') in item_uniques
    submission_uniques = {tuple(row['column_names']) for row in
                          inspector.get_unique_constraints('assessment_submission')}
    assert ('tenant_id', 'member_id', 'course_id', 'scene', 'version',
            'client_event_id') in submission_uniques
    assert ('tenant_id', 'member_id', 'course_id', 'scene', 'version',
            'question_id', 'attempt_no') in submission_uniques
    checks = inspector.get_check_constraints('assessment_submission')
    assert any('attempt_no' in (row.get('sqltext') or '') for row in checks)
    assert {row['referred_table'] for row in
            inspector.get_foreign_keys('assessment_submission')} == {
                'tenant_member', 'published_course'}
    assert {row['referred_table'] for row in
            inspector.get_foreign_keys('published_assessment_item')} == {
                'published_course', 'tenant'}
    with engine.connect() as connection:
        assert connection.exec_driver_sql('PRAGMA foreign_key_check').all() == []

    command.downgrade(config, '20261203_work_social')
    assert not {'published_assessment_item', 'assessment_submission'} & set(
        inspect(engine).get_table_names())
    engine.dispose()
    command.upgrade(config, 'head')
    assert {'published_assessment_item', 'assessment_submission'} <= set(
        inspect(create_engine(database_url)).get_table_names())


def test_publish_extracts_normalized_questions_and_redacts_student_answers(ctx):
    document = base_document([ctx['scene']], title='题库归一化', two_sections=True)
    document['interactive']['resources'] = [
        {'id': 'quiz-one', 'type': 'quiz', 'section_id': 'section1', 'questions': [
            {'id': 'explicit-q1', 'question': '单选题一', 'options': ['缓', '陡'],
             'answer': 'B', 'explanation': '解析一'},
            {'id': 'explicit-q2', 'question': '单选题二',
             'options': [{'text': '甲'}, {'text': '乙'}, {'text': '丙'}],
             'correct_index': 0, 'explanation': '解析二', 'knowledge_point': '斜率'},
            {'question': '缺少答案', 'options': ['甲', '乙']},
            {'id': 'ambiguous', 'question': '文本重复', 'options': ['同', '同'], 'answer': '同'},
            {'question': '开放题', 'options': ['仅一项'], 'answer': 'A'},
            {'id': 'explicit-q1', 'question': '重复编号', 'options': ['一', '二'],
             'answer': '1', 'topic': ['截距', '概念']},
            {'question': '数字字符串', 'options': ['一', '二', '三'], 'correct_answer': '2',
             'analysis': '用 analysis 作为解析'},
        ]},
        {'id': 'quiz-two', 'type': 'assessment', 'source_block_id': 'block2',
         'config': {'questions': [
             {'question': '配置题', 'options': ['错', '对'], 'answer_index': 1, 'tag': '截距'},
             {'question': '文本答案', 'options': ['红', '蓝'], 'answer': '蓝', 'tag': '截距'},
         ]}},
        {'id': 'lab', 'type': 'experiment', 'section_id': 'section2'},
    ]
    publish(ctx, document)
    app = ctx['app']
    with app.state.session_factory() as db:
        rows = list(db.scalars(select(PublishedAssessmentItem).where(
            PublishedAssessmentItem.course_id == 'course-a',
            PublishedAssessmentItem.version == 'v1',
        ).order_by(PublishedAssessmentItem.resource_index,
                   PublishedAssessmentItem.question_index)))
        assert [row.question_id for row in rows] == [
            'explicit-q1', 'explicit-q2', 'q-quiz-one-6', 'q-quiz-one-7',
            'q-quiz-two-1', 'q-quiz-two-2']
        by_id = {row.question_id: row for row in rows}
        assert (by_id['explicit-q1'].section_id, by_id['explicit-q1'].knowledge_point,
                by_id['explicit-q1'].knowledge_point_source) == (
                    'section1', '斜率概念', 'section')
        assert by_id['explicit-q1'].correct_index == 1
        assert by_id['explicit-q1'].options_json == ['缓', '陡']
        assert by_id['explicit-q1'].explanation == '解析一'
        assert by_id['explicit-q2'].options_json == ['甲', '乙', '丙']
        assert (by_id['explicit-q2'].correct_index, by_id['explicit-q2'].knowledge_point,
                by_id['explicit-q2'].knowledge_point_source) == (0, '斜率', 'question')
        assert by_id['q-quiz-one-6'].knowledge_point == '截距、概念'
        assert by_id['q-quiz-one-6'].correct_index == 1
        assert by_id['q-quiz-one-7'].explanation == '用 analysis 作为解析'
        assert by_id['q-quiz-one-7'].knowledge_point == '斜率概念'
        assert by_id['q-quiz-two-1'].section_id == 'section2'
        assert (by_id['q-quiz-two-1'].correct_index, by_id['q-quiz-two-1'].knowledge_point,
                by_id['q-quiz-two-1'].knowledge_point_source) == (1, '截距', 'question')
        assert by_id['q-quiz-two-2'].correct_index == 1
        stored = db.scalar(select(PublishedCourse).where(
            PublishedCourse.course_id == 'course-a'))['lesson_json'] if False else db.scalar(
                select(PublishedCourse).where(PublishedCourse.course_id == 'course-a')).lesson_json
        assert stored['interactive']['resources'][0]['questions'][0]['answer'] == 'B'
        assert stored['interactive']['resources'][0]['questions'][0]['explanation'] == '解析一'

    content = ok(ctx['pupil'].get('/courses/course-a/content?scene=' + ctx['scene']))
    assert content['version'] == 'v1'
    assert content['course']['capabilities']['assessment'] is False
    visible = content['interactive']['resources']

    def walk(node):
        if isinstance(node, dict):
            yield node
            for value in node.values():
                yield from walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from walk(value)

    for node in walk(content):
        assert not (set(node) & SECRET_FIELDS), node
    quiz_one = visible[0]['questions']
    assert len(quiz_one) == 7
    assert quiz_one[0]['assessment_question_id'] == 'explicit-q1'
    assert quiz_one[0]['assessment_section_id'] == 'section1'
    assert quiz_one[0]['knowledge_point'] == '斜率概念'
    assert quiz_one[0]['server_graded'] is True
    assert 'answer' not in quiz_one[0] and 'explanation' not in quiz_one[0]
    assert [question.get('server_graded', False) for question in quiz_one] == [
        True, True, False, False, False, True, True]
    assert quiz_one[2] == {'question': '缺少答案', 'options': ['甲', '乙']}
    assert quiz_one[3] == {'id': 'ambiguous', 'question': '文本重复', 'options': ['同', '同']}
    assert quiz_one[4] == {'question': '开放题', 'options': ['仅一项']}
    for skipped in quiz_one[2:5]:
        assert 'assessment_question_id' not in skipped
        assert 'server_graded' not in skipped
    assessment_questions = visible[1]['config']['questions']
    assert [question.get('assessment_question_id') for question in assessment_questions] == [
        'q-quiz-two-1', 'q-quiz-two-2']
    assert 'answer_index' not in assessment_questions[0]
    assert assessment_questions[0]['assessment_section_id'] == 'section2'

    newer = deepcopy(document)
    newer['version'] = newer['course']['revision'] = 'v2'
    newer['sections'][0]['blocks'][0]['text'] = '更新后的说明。'
    publish(ctx, newer)
    with app.state.session_factory() as db:
        versions = dict(db.execute(select(PublishedAssessmentItem.version,
                                          func.count()).group_by(
            PublishedAssessmentItem.version)).all())
        assert versions == {'v1': 6, 'v2': 6}


def test_submission_validation_bounds_and_roles(ctx):
    publish(ctx, quiz_document(ctx))
    pupil, scene, app = ctx['pupil'], ctx['scene'], ctx['app']
    outsider, _ = add_student(ctx, '101002', '乙同学', classroom=ctx['other_class'])
    path = '/courses/course-a/assessments/submissions?scene=' + scene
    payload = {'version': 'v1', 'question_id': 'q1', 'selected_index': 0,
               'client_event_id': 'validation-event-1'}
    error(pupil.write(path, {**payload, 'question_id': 'missing-question'}),
          422, 'INVALID_QUESTION')
    error(pupil.write(path, {**payload, 'selected_index': 2}), 422, 'INVALID_OPTION')
    error(pupil.write(path, {**payload, 'selected_index': -1}), 422, 'INVALID_OPTION')
    error(pupil.write(path, {**payload, 'selected_index': True}), 422)
    error(pupil.write(path, {**payload, 'version': 'v0'}), 409, 'COURSE_VERSION_CHANGED')
    error(pupil.write('/courses/course-a/assessments/submissions?scene=' + ctx['other_scene'],
                      payload), 404, 'COURSE_UNAVAILABLE')
    error(pupil.write('/courses/course-a/assessments/submissions?scene=teacher-preview',
                      payload), 404, 'COURSE_UNAVAILABLE')
    error(outsider.write(path, payload), 404, 'COURSE_UNAVAILABLE')
    # Published-course routes select the student portal, so the teacher cookie is rejected.
    error(ctx['teacher'].write(path, payload), 401, 'AUTH_REQUIRED')
    error(ctx['teacher'].get('/courses/course-a/assessments/me?scene=' + scene),
          401, 'AUTH_REQUIRED')
    error(pupil.write(path, {**payload, 'unexpected': True}), 422)
    error(pupil.write(path, {**payload, 'client_event_id': 'short'}), 422)
    error(pupil.get('/courses/course-a/assessments/me?scene=' + scene + '&version=v0'),
          409, 'COURSE_VERSION_CHANGED')
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AssessmentSubmission)) == 0


def test_submission_idempotency_attempts_and_personal_replay(ctx):
    publish(ctx, quiz_document(ctx))
    pupil, scene, app = ctx['pupil'], ctx['scene'], ctx['app']
    path = '/courses/course-a/assessments/submissions?scene=' + scene
    other, _ = add_student(ctx, '101002', '乙同学')
    payload = {'version': 'v1', 'question_id': 'q1', 'selected_index': 0,
               'client_event_id': 'idem-event-0001'}
    key = str(uuid4())
    first = ok(pupil.write(path, payload, key=key))
    assert first['question_id'] == 'q1'
    assert first['section_id'] == 'section1'
    assert first['knowledge_point'] == '斜率'
    assert first['attempt_no'] == 1
    assert first['selected_index'] == 0
    assert first['is_correct'] is False
    assert first['explanation'] == '解析一'
    assert first['submitted_at']
    # Same idempotency key + same body, then a new key for the same client event.
    assert ok(pupil.write(path, payload, key=key)) == first
    assert ok(pupil.write(path, payload)) == first
    # The client event is bound to the same answer even under a different key.
    error(pupil.write(path, {**payload, 'selected_index': 1}), 409, 'IDEMPOTENCY_CONFLICT')
    # Reusing a key for another body is rejected too.
    error(pupil.write(path, {**payload, 'selected_index': 1}, key=key),
          409, 'IDEMPOTENCY_CONFLICT')
    second = ok(pupil.write(path, {**payload, 'selected_index': 1,
                                   'client_event_id': 'idem-event-0002'}))
    assert second['attempt_no'] == 2 and second['is_correct'] is True
    assert second['selected_index'] == 1
    with app.state.session_factory() as db:
        records = list(db.scalars(select(AssessmentSubmission).order_by(
            AssessmentSubmission.attempt_no)))
        assert [(row.attempt_no, row.selected_index, row.is_correct) for row in records] == [
            (1, 0, False), (2, 1, True)]
        assert all(row.graded_by == 'server' and row.member_id == ctx['pupil_id']
                   for row in records)
    mine = ok(pupil.get('/courses/course-a/assessments/me?scene=' + scene + '&version=v1'))
    assert mine['version'] == 'v1'
    assert mine['items'] == [{
        'question_id': 'q1', 'section_id': 'section1', 'knowledge_point': '斜率',
        'first_is_correct': False, 'latest_selected_index': 1, 'latest_is_correct': True,
        'attempt_count': 2, 'explanation': '解析一'}]
    # Unanswered questions are absent, and another student cannot see this replay.
    assert 'q2' not in {item['question_id'] for item in mine['items']}
    assert ok(other.get('/courses/course-a/assessments/me?scene=' + scene))['items'] == []


def test_concurrent_submissions_get_unique_sequential_attempts(ctx):
    publish(ctx, quiz_document(ctx))
    pupil, scene, app = ctx['pupil'], ctx['scene'], ctx['app']
    path = '/courses/course-a/assessments/submissions?scene=' + scene
    clients = []
    for _ in range(4):
        other = ctx['factory']()
        other.login('101001', 'student')
        clients.append(other)
    gate = Barrier(4)

    def submit(index):
        gate.wait(timeout=10)
        return clients[index].write(path, {
            'version': 'v1', 'question_id': 'q1', 'selected_index': 0,
            'client_event_id': f'concurrent-event-{index}',
        })

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = [future.result(timeout=60) for future in
                     [pool.submit(submit, index) for index in range(4)]]
    for response in responses:
        assert response.status_code == 200, response.text
    assert sorted(response.json()['attempt_no'] for response in responses) == [1, 2, 3, 4]
    with app.state.session_factory() as db:
        records = list(db.scalars(select(AssessmentSubmission).order_by(
            AssessmentSubmission.attempt_no)))
        assert [row.attempt_no for row in records] == [1, 2, 3, 4]
        assert len({row.client_event_id for row in records}) == 4

    duplicate_clients = []
    for _ in range(2):
        other = ctx['factory']()
        other.login('101001', 'student')
        duplicate_clients.append(other)
    duplicate_gate = Barrier(2)
    duplicate_payload = {'version': 'v1', 'question_id': 'q1', 'selected_index': 1,
                         'client_event_id': 'concurrent-same-event'}

    def replay(index):
        duplicate_gate.wait(timeout=10)
        return duplicate_clients[index].write(path, duplicate_payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replayed = [future.result(timeout=60) for future in
                    [pool.submit(replay, index) for index in range(2)]]
    assert all(response.status_code == 200 for response in replayed), [
        response.text for response in replayed]
    assert [response.json()['attempt_no'] for response in replayed] == [5, 5]
    with app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(AssessmentSubmission)) == 5


def analytics_fixture(ctx):
    """Three classmates, one outsider, two covered courses and one bare course."""
    app = ctx['app']
    second, second_id = add_student(ctx, '101002', '乙同学')
    third, third_id = add_student(ctx, '101003', '丙同学')
    outsider, outsider_id = add_student(ctx, '101004', '丁同学',
                                        classroom=ctx['other_class'])
    course_a = base_document([ctx['scene'], ctx['other_scene'], 'gongkai'],
                             course_id='course-a', title='课程甲', two_sections=True)
    course_a['interactive']['resources'] = [
        {'id': 'quiz-a1', 'type': 'quiz', 'section_id': 'section1', 'questions': [
            {'id': 'a1', 'question': '斜率题一', 'options': ['变小', '变大', '不变'],
             'correct_index': 0, 'explanation': '解析A1', 'knowledge_point': '斜率'},
            {'id': 'a2', 'question': '斜率题二', 'options': ['甲', '乙', '丙'],
             'answer': 'B', 'explanation': '解析A2', 'knowledge_point': '斜率'},
        ]},
        {'id': 'quiz-a2', 'type': 'quiz', 'section_id': 'section2', 'questions': [
            {'id': 'a3', 'question': '截距题', 'options': ['一', '二', '三'],
             'correct_index': 2, 'explanation': '解析A3', 'knowledge_point': '截距'},
        ]},
    ]
    course_b = base_document([ctx['scene']], course_id='course-b', title='课程乙')
    course_b['interactive']['resources'] = [{
        'id': 'quiz-b1', 'type': 'quiz', 'section_id': 'section1', 'questions': [
            {'id': 'b1', 'question': '基础题', 'options': ['错误', '正确'],
             'answer': 'B', 'explanation': '解析B1', 'knowledge_point': '基础'},
        ]}]
    course_c = base_document([ctx['scene']], course_id='course-c', title='无题库课程')
    course_c['interactive'] = None
    publish(ctx, course_c)
    publish(ctx, course_b)
    publish(ctx, course_a)
    def submit(client, scene, question, selected, event, course_id='course-a'):
        return ok(client.write('/courses/' + course_id + '/assessments/submissions?scene=' + scene, {
            'version': 'v1', 'question_id': question, 'selected_index': selected,
            'client_event_id': event,
        }))

    # p1: first wrong then right on a1; right a2; wrong b1. Public correct a1 excluded.
    submit(ctx['pupil'], ctx['scene'], 'a1', 1, 'student-one-a1-first')
    submit(ctx['pupil'], ctx['scene'], 'a1', 0, 'student-one-a1-latest')
    submit(ctx['pupil'], ctx['scene'], 'a2', 1, 'student-one-a2')
    submit(ctx['pupil'], ctx['scene'], 'b1', 0, 'student-one-b1', 'course-b')
    submit(ctx['pupil'], 'gongkai', 'a1', 0, 'student-one-a1-public')
    # p2: right a1; wrong then right a3; right b1.
    submit(second, ctx['scene'], 'a1', 0, 'student-two-a1')
    submit(second, ctx['scene'], 'a3', 0, 'student-two-a3-first')
    submit(second, ctx['scene'], 'a3', 2, 'student-two-a3-latest')
    submit(second, ctx['scene'], 'b1', 1, 'student-two-b1', 'course-b')
    # p3: wrong b1 only.
    submit(third, ctx['scene'], 'b1', 0, 'student-three-b1', 'course-b')
    # p4: class outsider in another classroom; never enters this class's numbers.
    submit(outsider, ctx['other_scene'], 'a1', 0, 'student-four-a1')
    return dict(second=second, second_id=second_id, third=third, third_id=third_id,
                outsider=outsider, outsider_id=outsider_id, course_a=course_a)


def test_teacher_analytics_denominators_coverage_and_filters(ctx):
    f = analytics_fixture(ctx)
    app, instructor, pupil = ctx['app'], ctx['teacher'], ctx['pupil']
    path = '/classrooms/' + ctx['classroom']['id'] + '/learning-analytics/assessments'
    reading = '/classrooms/' + ctx['classroom']['id'] + '/learning-analytics'

    result = ok(instructor.get(path))
    assert result['classroom']['id'] == ctx['classroom']['id']
    assert {row['id'] for row in result['covered_courses']} == {'course-a', 'course-b'}
    assert [row['id'] for row in result['uncovered_courses']] == ['course-c']
    assert result['summary'] == {
        'members': 3, 'total_questions': 4, 'participants': 3,
        'participation_rate': 100, 'completed_all_learners': 0,
        'first_try_accuracy': 43, 'latest_accuracy': 71, 'total_submissions': 9}
    assert result['selection'] == {'course_id': '', 'section_id': '', 'knowledge_point': ''}

    points = {row['knowledge_point']: row for row in result['knowledge_points']}
    assert [row['knowledge_point'] for row in result['knowledge_points']] == [
        '截距', '基础', '斜率']
    assert points['斜率'] == {
        'knowledge_point': '斜率', 'knowledge_point_source': 'question',
        'course_id': 'course-a', 'course_title': '课程甲', 'section_id': 'section1',
        'question_count': 2, 'answered_learners': 2, 'first_try_correct': 2,
        'first_try_total': 3, 'first_try_accuracy': 67, 'latest_accuracy': 100,
        'low_sample': True}
    assert (points['基础']['answered_learners'], points['基础']['first_try_accuracy'],
            points['基础']['low_sample']) == (3, 33, False)
    assert (points['截距']['first_try_accuracy'], points['截距']['latest_accuracy'],
            points['截距']['low_sample']) == (0, 100, True)

    questions = {row['question_id']: row for row in result['questions']}
    assert set(questions) == {'a1', 'a2', 'a3', 'b1'}
    assert (questions['a1']['answered_learners'], questions['a1']['first_try_accuracy'],
            questions['a1']['latest_accuracy']) == (2, 50, 100)
    assert questions['a1']['option_counts'] == [
        {'option_index': 0, 'option_text': '变小', 'count': 1},
        {'option_index': 1, 'option_text': '变大', 'count': 1},
        {'option_index': 2, 'option_text': '不变', 'count': 0},
    ]
    assert (questions['a2']['first_try_accuracy'], questions['a2']['latest_accuracy']) == (100, 100)
    assert (questions['a3']['first_try_accuracy'], questions['a3']['latest_accuracy']) == (0, 100)
    assert [item['count'] for item in questions['b1']['option_counts']] == [2, 1]
    assert questions['a1']['stem_summary'] == '斜率题一'
    assert questions['a1']['options'] == ['变小', '变大', '不变']

    items = {row['member_id']: row for row in result['items']}
    assert set(items) == {ctx['pupil_id'], f['second_id'], f['third_id']}
    first = items[ctx['pupil_id']]
    assert (first['answered_questions'], first['total_questions'],
            first['first_try_accuracy'], first['latest_accuracy']) == (3, 4, 33, 67)
    assert first['weak_points'] == ['斜率', '基础']
    assert first['has_previous_version'] is False and first['last_submitted_at']
    details = {row['question_id']: row for row in first['question_details']}
    assert set(details) == {'a1', 'a2', 'a3', 'b1'}
    assert (details['a1']['answered'], details['a1']['first_is_correct'],
            details['a1']['latest_selected_index'], details['a1']['latest_is_correct'],
            details['a1']['attempt_count']) == (True, False, 0, True, 2)
    assert (details['a3']['answered'], details['a3']['first_is_correct'],
            details['a3']['latest_is_correct'], details['a3']['attempt_count']) == (
                False, None, None, 0)
    second = items[f['second_id']]
    assert (second['answered_questions'], second['first_try_accuracy'],
            second['latest_accuracy']) == (3, 67, 100)
    assert second['weak_points'] == ['截距']
    second_details = {row['question_id']: row for row in second['question_details']}
    assert (second_details['a3']['first_is_correct'],
            second_details['a3']['latest_selected_index'],
            second_details['a3']['latest_is_correct']) == (False, 2, True)
    third = items[f['third_id']]
    assert (third['answered_questions'], third['first_try_accuracy'],
            third['latest_accuracy'], third['weak_points']) == (1, 0, 0, ['基础'])
    assert f['outsider_id'] not in items

    # Bare course stays out of denominators and reports null rather than false zeroes.
    bare = ok(instructor.get(path + '?course_id=course-c'))
    assert bare['covered_courses'] == [] and [row['id'] for row in
                                              bare['uncovered_courses']] == ['course-c']
    assert bare['summary'] == {
        'members': 3, 'total_questions': 0, 'participants': 0,
        'participation_rate': None, 'completed_all_learners': 0,
        'first_try_accuracy': None, 'latest_accuracy': None, 'total_submissions': 0}
    assert bare['knowledge_points'] == [] and bare['questions'] == []
    assert all(row['answered_questions'] == 0 and row['question_details'] == [] and
               row['first_try_accuracy'] is None for row in bare['items'])

    scoped = ok(instructor.get(path + '?course_id=course-a'))
    assert scoped['summary']['total_questions'] == 3
    assert scoped['summary']['first_try_accuracy'] == 50
    assert scoped['summary']['total_submissions'] == 6
    assert {row['course_id'] for row in scoped['questions']} == {'course-a'}
    section = ok(instructor.get(path + '?course_id=course-a&section_id=section2'))
    assert [row['question_id'] for row in section['questions']] == ['a3']
    assert section['summary']['participants'] == 1
    assert section['summary']['participation_rate'] == 33
    assert section['summary']['first_try_accuracy'] == 0
    assert section['summary']['latest_accuracy'] == 100
    point = ok(instructor.get(path + '?course_id=course-a&knowledge_point=截距'))
    assert point['selection']['knowledge_point'] == '截距'
    assert [row['question_id'] for row in point['questions']] == ['a3']
    assert [row['knowledge_point'] for row in point['knowledge_points']] == ['截距']

    main = ok(instructor.get(reading))
    assert main['capabilities'] == {'reading': True, 'assessments': True, 'experiments': False}
    assert ok(instructor.get(reading + '?course_id=course-b'))['capabilities']['assessments'] is True
    assert ok(instructor.get(reading + '?course_id=course-c'))['capabilities']['assessments'] is False
    error(pupil.get(path), 403, 'ROLE_FORBIDDEN')
    error(instructor.get(path + '?course_id=missing'), 404, 'ANALYTICS_COURSE_NOT_FOUND')
    error(instructor.get(path + '?course_id=course-a&section_id=missing'),
          404, 'ANALYTICS_SECTION_NOT_FOUND')

    # Republishing creates a new bank while old-version records only mark history.
    newer = deepcopy(f['course_a'])
    newer['version'] = newer['course']['revision'] = 'v2'
    newer['sections'][0]['blocks'][0]['text'] = '第二版说明。'
    publish(ctx, newer)
    after = ok(instructor.get(path))
    assert {row['id']: row['version'] for row in after['covered_courses']}['course-a'] == 'v2'
    assert after['summary']['total_questions'] == 4
    assert after['summary']['participants'] == 3
    assert after['summary']['total_submissions'] == 3
    after_items = {row['member_id']: row for row in after['items']}
    assert after_items[ctx['pupil_id']]['has_previous_version'] is True
    assert after_items[f['second_id']]['has_previous_version'] is True
    assert after_items[f['third_id']]['has_previous_version'] is False
    assert after_items[ctx['pupil_id']]['answered_questions'] == 1
    with app.state.session_factory() as db:
        versions = dict(db.execute(
            select(PublishedAssessmentItem.version, func.count()).where(
                PublishedAssessmentItem.course_id == 'course-a').group_by(
                PublishedAssessmentItem.version)).all())
        assert versions == {'v1': 3, 'v2': 3}


def test_course_accuracy_weights_raw_records_and_never_invents_zero(ctx):
    f = analytics_fixture(ctx)
    instructor = ctx['teacher']
    path = '/classrooms/' + ctx['classroom']['id'] + '/learning-analytics/assessments'

    result = ok(instructor.get(path))
    rows = result['course_accuracy']
    assert [row['course_id'] for row in rows] == [
        row['id'] for row in result['covered_courses']]
    by_course = {row['course_id']: row for row in rows}
    assert by_course['course-a'] == {
        'course_id': 'course-a', 'title': '课程甲', 'question_count': 3,
        'answered_learners': 2, 'first_try_correct': 2, 'first_try_total': 4,
        'first_try_accuracy': 50, 'latest_correct': 4, 'latest_total': 4,
        'latest_accuracy': 100}
    assert by_course['course-b'] == {
        'course_id': 'course-b', 'title': '课程乙', 'question_count': 1,
        'answered_learners': 3, 'first_try_correct': 1, 'first_try_total': 3,
        'first_try_accuracy': 33, 'latest_correct': 1, 'latest_total': 3,
        'latest_accuracy': 33}
    # The chart values are weighted from raw records: (2+1)/(4+3) = 43, matching the
    # summary, rather than the biased mean of per-course percentages (50+33)/2 = 41.5.
    assert sum(row['first_try_correct'] for row in rows) == 3
    assert sum(row['first_try_total'] for row in rows) == 7
    assert result['summary']['first_try_accuracy'] == 43
    assert sum(row['latest_correct'] for row in rows) == 5
    assert sum(row['latest_total'] for row in rows) == 7
    assert result['summary']['latest_accuracy'] == 71

    # Scope filters narrow both the per-course denominators and the question count.
    scoped = ok(instructor.get(path + '?course_id=course-a'))
    assert [row['course_id'] for row in scoped['course_accuracy']] == ['course-a']
    assert scoped['course_accuracy'][0]['first_try_accuracy'] == 50
    section = ok(instructor.get(path + '?course_id=course-a&section_id=section2'))
    section_rows = {row['course_id']: row for row in section['course_accuracy']}
    assert section_rows['course-a'] == {
        'course_id': 'course-a', 'title': '课程甲', 'question_count': 1,
        'answered_learners': 1, 'first_try_correct': 0, 'first_try_total': 1,
        'first_try_accuracy': 0, 'latest_correct': 1, 'latest_total': 1,
        'latest_accuracy': 100}
    # A course scope narrows the catalog to that course only.
    assert [row['course_id'] for row in section['course_accuracy']] == ['course-a']
    # A covered course with no question matching the knowledge point answers nothing.
    point = ok(instructor.get(path + '?knowledge_point=截距'))
    point_rows = {row['course_id']: row for row in point['course_accuracy']}
    assert [row['course_id'] for row in point['course_accuracy']] == [
        row['id'] for row in point['covered_courses']]
    point_row = point_rows['course-a']
    assert (point_row['question_count'], point_row['first_try_total'],
            point_row['first_try_accuracy'], point_row['latest_accuracy']) == (1, 1, 0, 100)
    empty_row = point_rows['course-b']
    assert (empty_row['question_count'], empty_row['answered_learners'],
            empty_row['first_try_total'], empty_row['latest_total']) == (0, 0, 0, 0)
    assert empty_row['first_try_accuracy'] is None and empty_row['latest_accuracy'] is None

    # No covered course (bare course-c) -> empty array, not a fabricated zero row.
    bare = ok(instructor.get(path + '?course_id=course-c'))
    assert bare['covered_courses'] == [] and bare['course_accuracy'] == []

    # A freshly published covered course has no attempts: totals 0 and null accuracy.
    publish(ctx, quiz_document(ctx, course_id='course-d', title='未答课程'))
    fresh = ok(instructor.get(path))
    fresh_rows = {row['course_id']: row for row in fresh['course_accuracy']}
    assert fresh_rows['course-d'] == {
        'course_id': 'course-d', 'title': '未答课程', 'question_count': 2,
        'answered_learners': 0, 'first_try_correct': 0, 'first_try_total': 0,
        'first_try_accuracy': None, 'latest_correct': 0, 'latest_total': 0,
        'latest_accuracy': None}

    # Republishing course-a as v2 keeps old v1 submissions out of the new numbers.
    newer = deepcopy(f['course_a'])
    newer['version'] = newer['course']['revision'] = 'v2'
    publish(ctx, newer)
    after = ok(instructor.get(path))
    after_rows = {row['course_id']: row for row in after['course_accuracy']}
    assert [row['course_id'] for row in after['course_accuracy']] == [
        row['id'] for row in after['covered_courses']]
    assert after_rows['course-a'] == {
        'course_id': 'course-a', 'title': '课程甲', 'question_count': 3,
        'answered_learners': 0, 'first_try_correct': 0, 'first_try_total': 0,
        'first_try_accuracy': None, 'latest_correct': 0, 'latest_total': 0,
        'latest_accuracy': None}
    # Unchanged legacy fields keep their meaning: only course-b attempts remain.
    assert after['summary']['first_try_accuracy'] == 33
    assert after['summary']['participants'] == 3
