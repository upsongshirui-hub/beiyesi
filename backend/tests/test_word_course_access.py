"""Real auth/course boundaries for opaque-iframe Word resource capabilities."""
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuthSession, ClassroomMember, PublishedCourse, TenantMember, UserAccount, utcnow
from app.security import digest, hash_password
from test_m1 import Client
from test_qmd_api import PASSWORD, workflow, ok
from test_word_course_bridge import completed, prepare


def raw_get(client, url):
    return client.http.get(url)


@pytest.fixture
def ready_teacher(workflow):
    app, teacher, source_id, item, job, output = completed(workflow)
    ready = ok(prepare(teacher, job))
    site = ok(teacher.get(f'/source-documents/{source_id}/word-course-preview'))['wordSite']
    return SimpleNamespace(app=app, teacher=teacher, source_id=source_id, item=item,
                           job=job, output=output, ready=ready, site=site, factory=workflow[2])


@pytest.fixture
def published_word(ready_teacher, workflow):
    state = ready_teacher
    app, settings, _ = workflow
    pupils = []
    for login_name in ('word-pupil', 'word-outsider'):
        with app.state.session_factory() as db:
            user = UserAccount(tenant_id=settings.tenant_id, login_name=login_name,
                               password_hash=hash_password(PASSWORD), status='active', must_set_password=False)
            db.add(user)
            db.flush()
            member = TenantMember(tenant_id=settings.tenant_id, user_id=user.id,
                                  role='student', display_name=login_name, status='active')
            db.add(member)
            db.commit()
            member_id = member.id
        client = Client(app)
        client.login(login_name, 'student', password=PASSWORD)
        pupils.append((client, member_id))
    state.pupil, state.pupil_id = pupils[0]
    state.outsider, _ = pupils[1]
    state.classroom = ok(state.teacher.post('/classrooms', {'name':'Word课程班', 'term':'2026秋'}))
    ok(state.pupil.write('/classroom-join-requests', {'join_code':state.classroom['join_code']}))
    state.published = ok(state.teacher.post(f'/source-documents/{state.source_id}/publish',
                                           {'public':False, 'classroom_ids':[state.classroom['id']]}))
    state.scene = state.published['scenes'][0]
    state.content_path = f"/courses/{state.published['course_id']}/content?scene={state.scene}&version={state.published['version']}"
    state.content = ok(state.pupil.get(state.content_path))
    state.student_site = state.content['interactive']['wordSite']
    yield state
    for client, _ in pupils:
        client.http.close()


def test_owner_preview_has_scoped_runnable_assets_and_retains_opaque_sandbox(ready_teacher):
    state = ready_teacher
    response = raw_get(state.teacher, state.site['url'])
    assert response.status_code == 200, response.text
    assert '成品解释' in response.text and 'data-jinke-preview-runtime="1"' in response.text
    assert 'sandbox allow-scripts' in response.headers['content-security-policy']
    assert 'allow-same-origin' not in response.headers['content-security-policy']
    assert response.headers['access-control-allow-origin'] == '*'
    worker = state.site['url'].replace('site/index.html', 'site/assets/worker.js')
    assert raw_get(state.teacher, worker).text == 'self.onmessage=()=>postMessage(42)'
    again = ok(state.teacher.get(f'/source-documents/{state.source_id}/word-course-preview'))['wordSite']
    assert again['url'] == state.site['url']
    assert 'url' not in state.item['word_authoring_delivery']['word_site']


def test_owner_can_preview_only_the_current_immutable_release(published_word):
    state = published_word
    course_id, version = state.published["course_id"], state.published["version"]
    path = f"/teacher/published-courses/{course_id}/preview?version={version}"
    preview = ok(state.teacher.get(path))
    assert preview["version"] == version
    assert preview["wordSite"]["url"].startswith("/api/v1/word-course-assets/")
    assert "scene=teacher-preview" in preview["mediaQuery"]
    assert raw_get(state.teacher, preview["wordSite"]["url"]).status_code == 200
    stale = state.teacher.get(f"/teacher/published-courses/{course_id}/preview?version=old-version")
    assert stale.status_code == 409 and stale.json()["code"] == "COURSE_VERSION_CHANGED"
    # Reuse the running application's lifespan for the second authenticated user.
    other = Client(state.app)
    try:
        other.login('teacher_b', 'teacher', password=PASSWORD)
        assert other.get(path).status_code == 404
    finally:
        other.http.close()
    assert state.pupil.get(path).status_code == 403
    ok(state.teacher.post(f"/teacher/published-courses/{course_id}/withdraw"))
    assert state.teacher.get(path).status_code == 404
    assert raw_get(state.teacher, preview['wordSite']['url']).status_code == 404


def test_other_teacher_cannot_issue_preview_and_unsigned_assets_are_unavailable(ready_teacher):
    state = ready_teacher
    intruder = state.factory('teacher_b')
    assert intruder.get(f'/source-documents/{state.source_id}/word-course-preview').status_code == 404
    with TestClient(state.app) as anonymous:
        assert anonymous.get('/api/v1/source-documents/' + state.source_id + '/word-course-preview').status_code == 401
        assert anonymous.get('/api/v1/word-course-assets/' + 'x' * 43 + '/site/index.html').status_code == 404
        assert anonymous.get('/api/v1/word-course-assets/short/site/index.html').status_code == 404
        # The opaque iframe intentionally has no auth cookie. The token remains
        # tied to its issuing live session, not a second cookie on every fetch.
        assert anonymous.get(state.site['url']).status_code == 200


def test_no_delivery_cannot_issue_a_course_preview(workflow):
    _, teacher, source_id, _, _, _ = completed(workflow)
    response = teacher.get(f'/source-documents/{source_id}/word-course-preview')
    assert response.status_code == 409 and response.json()['code'] == 'WORD_COURSE_NOT_READY'


def test_owner_logout_revokes_existing_asset_urls(ready_teacher):
    state = ready_teacher
    assert raw_get(state.teacher, state.site['url']).status_code == 200
    ok(state.teacher.post('/auth/logout'))
    assert raw_get(state.teacher, state.site['url']).status_code == 404


def test_teacher_grant_invalidates_after_a_different_delivery_is_registered(ready_teacher):
    state = ready_teacher
    state.item['word_authoring_delivery'] = deepcopy(state.item['word_authoring_delivery'])
    state.item['word_authoring_delivery']['word_site']['snapshotId'] = 'ws_' + 'e' * 64
    assert raw_get(state.teacher, state.site['url']).status_code == 404


@pytest.mark.parametrize('path', ['input/context.json', '.env', 'manifest.json', 'unknown.js',
    'site/%2e%2e/%2e%2e/input/context.json'])
def test_scoped_assets_never_read_inputs_or_unlisted_files(ready_teacher, path):
    state = ready_teacher
    base = state.site['url'].removesuffix('site/index.html')
    assert raw_get(state.teacher, base + path).status_code == 404


def test_valid_student_gets_complete_delivery_and_nonmember_cannot_open_it(published_word):
    state = published_word
    response = raw_get(state.pupil, state.student_site['url'])
    assert response.status_code == 200 and '只属于第二节' in response.text
    assert 'data-jinke-preview-runtime="1"' in response.text
    assert state.outsider.get(state.content_path).status_code == 404
    assert state.pupil.get(f'/source-documents/{state.source_id}/word-course-preview').status_code == 403
    with TestClient(state.app) as anonymous:
        assert anonymous.get('/api/v1' + state.content_path).status_code == 401


def test_publication_version_change_revokes_old_assets(published_word):
    state = published_word
    with state.app.state.session_factory() as db:
        course = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == state.published['course_id']))
        course.version = course.version + '-new'
        db.commit()
    response = raw_get(state.pupil, state.student_site['url'])
    assert response.status_code == 409 and response.json()['code'] == 'COURSE_VERSION_CHANGED'


def test_withdrawal_revokes_student_resource_urls(published_word):
    state = published_word
    ok(state.teacher.post(f"/teacher/published-courses/{state.published['course_id']}/withdraw"))
    assert raw_get(state.pupil, state.student_site['url']).status_code == 404


def test_losing_class_membership_revokes_student_resources(published_word):
    state = published_word
    with state.app.state.session_factory() as db:
        membership = db.scalar(select(ClassroomMember).where(ClassroomMember.member_id == state.pupil_id))
        membership.status = 'removed'
        db.commit()
    assert raw_get(state.pupil, state.student_site['url']).status_code == 404


@pytest.mark.parametrize('change', ['logout', 'expired-session', 'expired-grant', 'disabled-member'])
def test_student_session_or_member_invalidation_is_checked_on_each_asset(published_word, change):
    state = published_word
    token = urlsplit(state.student_site['url']).path.split('/')[4]
    grant = state.app.state.word_course_grants[digest(token)]
    if change == 'logout':
        ok(state.pupil.write('/auth/logout'))
    elif change == 'expired-grant':
        grant['expires'] = utcnow() - timedelta(seconds=1)
    else:
        with state.app.state.session_factory() as db:
            if change == 'expired-session':
                db.get(AuthSession, grant['session_id']).expires_at = utcnow() - timedelta(seconds=1)
            else:
                db.get(TenantMember, state.pupil_id).status = 'disabled'
            db.commit()
    assert raw_get(state.pupil, state.student_site['url']).status_code == 404


def test_deleted_source_revokes_both_teacher_and_student_urls(published_word):
    state = published_word
    # Simulate a deleted source whose old release is still in the DB. Access
    # must reject the deleted source even before publication cleanup runs.
    state.item['deleted_at'] = utcnow().isoformat()
    assert raw_get(state.teacher, state.site['url']).status_code == 404
    assert raw_get(state.pupil, state.student_site['url']).status_code == 404


def test_new_snapshot_in_published_lesson_cannot_be_fetched_with_old_grant(published_word):
    state = published_word
    with state.app.state.session_factory() as db:
        course = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == state.published['course_id']))
        changed = deepcopy(course.lesson_json)
        changed['interactive']['wordSite']['snapshotId'] = 'ws_' + 'a' * 64
        course.lesson_json = changed
        db.commit()
    assert raw_get(state.pupil, state.student_site['url']).status_code == 404


def test_a_capability_cannot_read_a_file_from_another_job_snapshot(ready_teacher, workflow):
    first = ready_teacher
    _, teacher, source_id, _, job, output = completed(workflow)
    (output / 'site/second-job-only.js').write_text('self.postMessage("second job")', encoding='utf-8')
    ok(prepare(teacher, job))
    second = ok(teacher.get(f'/source-documents/{source_id}/word-course-preview'))['wordSite']
    second_file = second['url'].replace('site/index.html', 'site/second-job-only.js')
    first_file = first.site['url'].replace('site/index.html', 'site/second-job-only.js')
    assert raw_get(teacher, second_file).status_code == 200
    assert raw_get(first.teacher, first_file).status_code == 404
