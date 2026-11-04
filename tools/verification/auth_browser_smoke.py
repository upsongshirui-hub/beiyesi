"""Authenticated teacher journeys against a disposable FastAPI/SQLite instance.

Real login, controllers and API handlers run locally. Only model/runtime/speech
boundaries are synthetic. Never starts or contacts the production service.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import traceback
from urllib.parse import urlsplit

PROJECT = Path(__file__).resolve().parents[2]
FEATURES = ("textbook-confirmation", "narration-publication", "account-administration")


def install_guard(report: dict) -> None:
    """Fail closed on real data/secret access and non-loopback Python sockets."""
    protected = [(PROJECT / "backend/data").resolve(), (PROJECT / "jinke.db").resolve(),
                 (PROJECT / "backend/.env").resolve(), (PROJECT / ".env").resolve()]

    def audit(event, args):
        if event == "socket.connect":
            address = args[1]
            if not isinstance(address, tuple) or address[0] not in {"127.0.0.1", "::1", "localhost"} or address[1] in {8000, 8010}:
                report["denied_external_connections"].append(str(address))
                raise RuntimeError("External network disabled for browser verification")
        if event in {"open", "os.listdir", "os.scandir", "sqlite3.connect", "os.mkdir", "os.remove", "os.rmdir", "os.rename"}:
            candidates = args[:2] if event == "os.rename" else args[:1]
            for candidate in candidates:
                if isinstance(candidate, (str, bytes, os.PathLike)):
                    path = Path(os.fsdecode(candidate)).resolve()
                    if any(path == root or path.is_relative_to(root) for root in protected):
                        report["denied_production_access"].append(str(path))
                        raise RuntimeError("Production data/secret access disabled for verification")

    sys.addaudithook(audit)


def configure_scratch(patch, scratch: Path) -> None:
    # Imports receive explicit scratch paths too; no ambient deployment .env is loaded.
    for key in list(os.environ):
        if key.endswith(("_API_KEY", "_TOKEN")) or key in {"GPT_API_KEY", "CREDENTIALS_PATH", "MODEL_PRICE_TABLE_PATH", "CONTENT_REVIEW_RULES_PATH"}:
            patch.delenv(key, raising=False)
    for key, value in {
        "JINKE_MODEL_TRANSPORT": "api", "JINKE_TOOL_TRANSPORT": "direct",
        "JINKE_MEDIA_TRANSPORT": "api", "JINKE_MODEL_ENV_FILE": str(scratch / "absent-model.env"),
        "DATABASE_URL": "sqlite:///" + (scratch / "unused-import.db").as_posix(),
        "QMD_STORAGE_DIR": str(scratch / "unused-materials"),
        "MEDIA_STORAGE_DIR": str(scratch / "unused-media"),
        "OCR_QUEUE_DIR": str(scratch / "unused-ocr"),
        "COOKIE_SECURE": "false", "SMS_MODE": "disabled", "REGISTRATION_MODE": "invite",
        "PORTAL_ENVIRONMENT_LABEL": "自动验证 · 隔离临时数据", "PRIMARY_PORTAL_URL": "",
    }.items():
        patch.setenv(key, value)


def api(page, path: str):
    result = page.evaluate("""async path => {
      const response=await fetch('/api/v1'+path,{credentials:'same-origin'});
      return {status:response.status,body:await response.json()};
    }""", path)
    assert result["status"] == 200, result
    return result["body"]


def login(page, origin: str, password: str, report: dict) -> None:
    page.goto(origin + "/login?portal=teacher", wait_until="networkidle")
    page.locator('#account').fill('teacher_a')
    page.locator('#login-password').fill(password)
    with page.expect_response(lambda response: response.url.endswith('/api/v1/auth/login') and response.request.method == 'POST') as response:
        page.locator('#submit').click()
    assert response.value.status == 200
    page.wait_for_url('**/teacher/#dashboard')
    page.locator('#teaching-nav a[href="#upload"]').wait_for()
    identity = api(page, '/auth/me')
    assert identity['role'] == 'teacher', identity
    report['checks'].append('Real teacher login form establishes an authenticated session against temporary SQLite.')


def account_checks(page, app, origin: str, output: Path, report: dict, teacher_password: str):
    from playwright.sync_api import expect
    from app.models import TenantMember, UserAccount
    from app.security import hash_password
    password = 'Admin123Safe'
    with app.state.session_factory() as db:
        user = UserAccount(tenant_id=app.state.settings.tenant_id, login_name='admin_test',
                           password_hash=hash_password(password), status='active', must_set_password=False)
        db.add(user)
        db.flush()
        db.add(TenantMember(tenant_id=app.state.settings.tenant_id, user_id=user.id, role='admin',
                            display_name='隔离管理员', status='active'))
        db.commit()

    registration_requests = []
    page.on('request', lambda request: registration_requests.append(request.url)
            if '/auth/registration-code' in request.url else None)
    page.goto(origin + '/login?mode=register', wait_until='networkidle')
    assert '贝叶斯' in page.title()
    assert page.locator('.auth-brand img').evaluate('(img) => img.complete && img.naturalWidth > 0')
    page.locator('#toggle').click()
    page.locator('#registration-dialog').wait_for(state='visible')
    assert '暂未接入验证码注册服务' in page.locator('#registration-dialog-description').inner_text()
    assert 'hidden' in (page.locator('#code-field').get_attribute('class') or '')
    page.screenshot(path=str(output / 'registration-dialog.png'), full_page=True, animations='disabled')
    page.locator('#registration-activate').click()
    page.locator('#activation-field').wait_for(state='visible')
    assert not registration_requests, registration_requests
    report['checks'].append('Bayes brand loads; registration button opens an administrator-provisioning dialog without entering SMS simulation; activation remains reachable.')

    config_route = '**/api/v1/auth/registration-config'
    def unavailable_config(route):
        route.fulfill(status=503, content_type='application/json', body='{"message":"synthetic unavailable"}')
    page.route(config_route, unavailable_config)
    try:
        page.goto(origin + '/login?mode=register', wait_until='networkidle')
        expect(page.locator('#code-field')).to_be_hidden()
        page.locator('#toggle').click()
        expect(page.locator('#registration-dialog')).to_be_visible()
        expect(page.locator('#code-field')).to_be_hidden()
        assert not registration_requests, registration_requests
    finally:
        page.unroute(config_route, unavailable_config)
    report['checks'].append('A failed registration-config request keeps both the register URL and register button closed to self-service and shows administrator guidance.')

    previous_mode, previous_sms = app.state.settings.registration_mode, app.state.settings.sms_mode
    app.state.settings.registration_mode, app.state.settings.sms_mode = 'self_service', 'development'
    try:
        page.goto(origin + '/login?portal=teacher', wait_until='networkidle')
        page.locator('#toggle').click()
        expect(page.locator('#code-field')).to_be_visible()
        expect(page.locator('#registration-dialog')).to_be_hidden()
        page.goto(origin + '/login?portal=teacher&mode=register', wait_until='networkidle')
        expect(page.locator('#code-field')).to_be_visible()
        page.locator('#account').fill('13900009091')
        page.locator('input[name=display_name]').fill('本机注册教师')
        page.locator('#login-password').fill('Registration123Safe')
        with page.expect_response(lambda r: r.url.endswith('/api/v1/auth/registration-code') and r.request.method == 'POST') as code_response:
            page.locator('#send-code').click()
        assert code_response.value.status == 200, code_response.value.text()
        code_payload = code_response.value.json()
        assert re.fullmatch(r'[0-9]{6}', code_payload['development_code'])
        expect(page.locator('#development-code')).to_contain_text('未发送短信')
        page.locator('#sms-code').fill(code_payload['development_code'])
        page.screenshot(path=str(output / 'registration-self-service-local.png'), full_page=True, animations='disabled')
        with page.expect_response(lambda r: r.url.endswith('/api/v1/auth/register') and r.request.method == 'POST') as registered:
            page.locator('#submit').click()
        assert registered.value.status == 201, registered.value.text()
        page.wait_for_url('**/teacher/#dashboard')
        self_registered = api(page, '/auth/me')
        assert self_registered['role'] == 'teacher' and self_registered['phone'] == '13900009091'
    finally:
        app.state.settings.registration_mode, app.state.settings.sms_mode = previous_mode, previous_sms
    report['checks'].append('Explicit self_service plus loopback development SMS enables both registration entries; the real code and register APIs create a temporary teacher and log in without sending SMS.')

    page.goto(origin + '/admin/login', wait_until='networkidle')
    page.locator('#account').fill('admin_test')
    page.locator('#login-password').fill(password)
    page.locator('#submit').click()
    page.wait_for_url('**/admin/')
    page.locator('#student-form').wait_for(state='visible')
    assert page.locator('#student-form').count() == 1
    assert page.locator('#roster-form input[type=file]').get_attribute('accept') == '.xlsx'
    with page.expect_download() as template_download:
        page.locator('#template').click()
    template_path = output / 'student-roster-template.xlsx'
    template_download.value.save_as(str(template_path))
    from openpyxl import load_workbook
    workbook = load_workbook(template_path)
    sheet = workbook.active
    assert list(next(sheet.iter_rows(values_only=True))) == ['学号', '姓名']
    sheet.delete_rows(2, sheet.max_row)
    sheet.append(['009901', '名单界面学生'])
    roster_path = output / 'synthetic-student-roster.xlsx'
    workbook.save(roster_path)
    workbook.close()
    page.locator('#roster-form input[type=file]').set_input_files(str(roster_path))
    with page.expect_response(lambda r: r.url.endswith('/api/v1/student-roster-imports') and r.request.method == 'POST') as preview:
        page.locator('#roster-form button').first.click()
    assert preview.value.status == 200, preview.value.text()
    expect(page.locator('#preview-table')).to_contain_text('名单界面学生')
    with page.expect_response(lambda r: r.url.endswith('/commit') and r.request.method == 'POST') as committed:
        page.locator('#commit').click()
    assert committed.value.status == 200, committed.value.text()
    expect(page.locator('#preview-summary')).to_contain_text('已创建')
    report['checks'].append('The real Excel template downloads, preserves text student numbers, and imports a synthetic roster through preview and commit controls.')
    page.locator('#student-form input[name=student_number]').fill('001888')
    page.locator('#student-form input[name=display_name]').fill('界面学生')
    with page.expect_response(lambda r: r.url.endswith('/api/v1/admin/students') and r.request.method == 'POST') as created_student:
        page.locator('#student-form button').click()
    assert created_student.value.status == 201, created_student.value.text()
    page.locator('#member-q').fill('001888')
    page.locator('#member-role').select_option('student')
    page.locator('#member-status').select_option('pending')
    with page.expect_response(lambda r: '/api/v1/admin/members?' in r.url and r.request.method == 'GET'):
        page.locator('#member-filter').click()
    expect(page.locator('#members')).to_contain_text('界面学生')
    expect(page.locator('#members [data-toggle]')).to_have_text('停用')
    page.locator('#members [data-toggle]').click()
    with page.expect_response(lambda r: r.url.endswith('/status') and r.request.method == 'POST') as pending_disabled:
        page.locator('#status-confirm').click()
    assert pending_disabled.value.status == 200, pending_disabled.value.text()
    assert pending_disabled.value.json()['status'] == 'disabled'
    page.locator('#member-status').select_option('disabled')
    expect(page.locator('#members [data-toggle]')).to_have_text('启用')
    page.locator('#members [data-toggle]').click()
    with page.expect_response(lambda r: r.url.endswith('/status') and r.request.method == 'POST') as pending_restored:
        page.locator('#status-confirm').click()
    assert pending_restored.value.status == 200, pending_restored.value.text()
    assert pending_restored.value.json()['status'] == 'pending'
    expect(page.locator('#message')).to_contain_text('仍需先激活')
    page.locator('#member-status').select_option('pending')
    expect(page.locator('#members span.tag')).to_have_text('待激活')
    expect(page.locator('#members [data-activate]')).to_be_visible()
    report['checks'].append('A pending student can be disabled from the actual account list; enabling restores pending status and activation controls without making the account login-ready.')
    page.locator('#member-q').fill('teacher_a')
    page.locator('#member-role').select_option('teacher')
    page.locator('#member-status').select_option('active')
    with page.expect_response(lambda r: '/api/v1/admin/members?' in r.url and r.request.method == 'GET') as response:
        page.locator('#member-filter').click()
    assert response.value.status == 200
    expect(page.locator('#members tbody tr')).to_have_count(1)
    expect(page.locator('#members')).to_contain_text('teacher_a')
    expect(page.locator('#audit-logs')).to_contain_text('创建学生')
    page.evaluate('window.scrollTo(0, 0)')
    page.screenshot(path=str(output / 'admin-account-filter.png'), full_page=True, animations='disabled')

    page.locator('#members [data-toggle]').click()
    teacher_member_id=page.locator('#members [data-toggle]').get_attribute('data-toggle')
    with page.expect_response(lambda r: r.url.endswith('/api/v1/admin/members/' + teacher_member_id + '/status') and r.request.method == 'POST') as disabled:
        page.locator('#status-confirm').click()
    assert disabled.value.status == 200
    page.locator('#member-status').select_option('disabled')
    with page.expect_response(lambda r: '/api/v1/admin/members?' in r.url and r.request.method == 'GET'):
        page.locator('#member-filter').click()
    page.locator('#members span.tag', has_text='停用').wait_for()

    page.goto(origin + '/login?portal=teacher', wait_until='networkidle')
    page.locator('#account').fill('teacher_a')
    page.locator('#login-password').fill(teacher_password)
    with page.expect_response(lambda r: r.url.endswith('/api/v1/auth/login') and r.request.method == 'POST') as rejected:
        page.locator('#submit').click()
    assert rejected.value.status == 401
    report['checks'].append('Administrator role/search/status filters work; disabling a teacher revokes access and the real login rejects subsequent credentials.')

    page.goto(origin + '/admin/', wait_until='networkidle')
    page.locator('#member-q').fill('teacher_a')
    page.locator('#member-role').select_option('teacher')
    page.locator('#member-status').select_option('disabled')
    with page.expect_response(lambda r: '/api/v1/admin/members?' in r.url and r.request.method == 'GET'):
        page.locator('#member-filter').click()
    page.locator('#members [data-toggle]').click()
    with page.expect_response(lambda r: '/api/v1/admin/members/' in r.url and r.url.endswith('/status') and r.request.method == 'POST') as enabled:
        page.locator('#status-confirm').click()
    assert enabled.value.status == 200
    page.locator('#member-status').select_option('active')
    with page.expect_response(lambda r: '/api/v1/admin/members?' in r.url and r.request.method == 'GET'):
        page.locator('#member-filter').click()
    page.locator('#members span.tag', has_text='正常').wait_for()
    page.goto(origin + '/login?portal=teacher', wait_until='networkidle')
    page.locator('#account').fill('teacher_a')
    page.locator('#login-password').fill(teacher_password)
    page.locator('#submit').click()
    page.wait_for_url('**/teacher/#dashboard')
    page.locator('#teaching-nav a[href="#upload"]').wait_for()
    palette = page.evaluate("""() => {
      const root=getComputedStyle(document.documentElement);
      return {green:root.getPropertyValue('--green').trim(), paper:root.getPropertyValue('--paper').trim(),
        body:getComputedStyle(document.body).backgroundColor,
        active:getComputedStyle(document.querySelector('.nav-item.active')).color};
    }""")
    assert palette == {'green': '#37715d', 'paper': '#f6f7f2', 'body': 'rgb(246, 247, 242)', 'active': 'rgb(43, 90, 74)'}, palette
    assert page.locator('.brand-mark img').evaluate('(img) => img.complete && img.naturalWidth > 0')
    assert '贝叶斯教师空间' in page.title()
    page.screenshot(path=str(output / 'teacher-celadon-desktop.png'), full_page=True, animations='disabled')
    page.set_viewport_size({'width': 390, 'height': 844})
    page.evaluate('window.scrollTo(0, 0)')
    page.locator('#menu-button').click()
    expect(page.locator('#sidebar')).to_have_class(re.compile(r'\bopen\b'))
    page.screenshot(path=str(output / 'teacher-celadon-mobile.png'), full_page=False, animations='disabled')
    page.set_viewport_size({'width': 1500, 'height': 1000})
    report['checks'].append('The restored teacher dashboard uses the original celadon tokens and computed body/navigation colors; Bayes logo loads and the mobile navigation opens normally.')
    report['checks'].append('Re-enabling the temporary teacher restores the normal teacher login and dashboard; all accounts are isolated fixtures.')
    portal_session_checks(page, app, origin, output, report, teacher_password)
    report['limitations'].append('Uses a local Edge browser and temporary SQLite only; no real SMS delivery, production account or external deployment is tested.')


def portal_session_checks(teacher_page, app, origin, output, report, password):
    """Exercise three real portal UIs sharing one browser cookie jar."""
    from playwright.sync_api import expect
    from app.models import TenantMember, UserAccount
    from app.security import hash_password
    with app.state.session_factory() as db:
        user = UserAccount(tenant_id=app.state.settings.tenant_id, login_name='portal.student',
                           password_hash=hash_password(password), status='active', must_set_password=False)
        db.add(user)
        db.flush()
        db.add(TenantMember(tenant_id=app.state.settings.tenant_id, user_id=user.id, role='student',
                            display_name='三端隔离学生', student_number='PORTAL001', status='active'))
        db.commit()
    context = teacher_page.context
    admin_page = context.new_page()
    admin_page.goto(origin + '/admin/', wait_until='networkidle')
    expect(admin_page.locator('#student-form')).to_be_visible()
    student_page = context.new_page()
    student_page.goto(origin + '/login?portal=student', wait_until='networkidle')
    student_page.locator('#account').fill('portal.student')
    student_page.locator('#login-password').fill(password)
    student_page.locator('#submit').click()
    student_page.wait_for_url('**/student/**')
    expect(student_page.get_by_role('button', name='退出登录', exact=True)).to_be_visible()
    for role, page in [('admin', admin_page), ('teacher', teacher_page), ('student', student_page)]:
        page.reload(wait_until='networkidle')
        assert api(page, '/auth/me')['role'] == role
        page.screenshot(path=str(output / f'concurrent-{role}.png'), full_page=True, animations='disabled')
    with admin_page.expect_download() as download:
        admin_page.locator('#template').click()
    assert download.value.failure() is None
    download.value.save_as(str(output / 'three-portal-roster-template.xlsx'))
    report['checks'].append('Three tabs in one browser context retain separate administrator, teacher and student identities after real student login and reloading every portal.')
    report['checks'].append('A native administrator Excel download still succeeds while all three role cookies are present.')
    student_page.get_by_role('button', name='退出登录', exact=True).click()
    student_page.wait_for_url('**/login?portal=student')
    assert api(admin_page, '/auth/me')['role'] == 'admin'
    assert api(teacher_page, '/auth/me')['role'] == 'teacher'
    teacher_page.goto(origin + '/teacher/#account', wait_until='networkidle')
    teacher_page.locator('[data-action="logout"]').click()
    teacher_page.wait_for_url('**/login?portal=teacher')
    assert api(admin_page, '/auth/me')['role'] == 'admin'
    admin_page.locator('#logout').click()
    admin_page.wait_for_url('**/admin/login')
    report['checks'].append('Actual student and teacher logout buttons invalidate only their own portal; administrator access remains live until its own logout button is used.')
    student_page.close()
    admin_page.close()


def textbook_checks(page, scratch: Path, app, sample_docx, executed: list, output: Path, report: dict):
    page.locator('#teaching-nav a[href="#upload"]').click()
    path = scratch / 'synthetic-chapter.docx'
    path.write_bytes(sample_docx())
    page.locator('#source-file-input').set_input_files(str(path))
    page.locator('#flow-course-title').fill('隔离验收课程')
    with page.expect_response(lambda response: response.url.endswith('/source-documents/uploads') and response.request.method == 'POST') as upload:
        page.locator('[data-course-action="upload"]').click()
    assert upload.value.status == 201, upload.value.text()
    uploaded = upload.value.json()
    source_id = uploaded['source_document_id']
    page.get_by_role('heading', name='确认章节与教学结构', exact=True).wait_for()
    assert len(uploaded['parse_result']['chapters']) >= 2
    assert not executed, 'Runtime must not start before teacher confirmation'
    assert not app.state.word_authoring_store.jobs
    page.locator('[name="course-scope"][value="selected"]').check()
    page.locator('[data-course-action="scope-clear"]').click()
    page.get_by_role('checkbox', name='选择 6.1 移动平均', exact=True).check()
    page.locator('#flow-audience').select_option(label='本科生 · 进阶')
    page.locator('#outline-objectives').fill('解释移动平均及其窗口选择')
    selected_id = next(node['id'] for node in uploaded['parse_result']['chapters'] if node['title'] == '6.1 移动平均')
    page.screenshot(path=str(output / 'textbook-confirmation.png'), full_page=True)
    report['checks'].append('Actual DOCX upload/parser exposes chapters; selecting one section and audience does not start a model job.')
    with page.expect_response(lambda response: response.url.endswith('/word-authoring/jobs') and response.request.method == 'POST') as authoring:
        with page.expect_response(lambda response: response.url.endswith('/confirm-outline') and response.request.method == 'POST') as confirmation:
            page.locator('[data-course-action="confirm"]').click()
    assert confirmation.value.status == 200, confirmation.value.text()
    assert authoring.value.status == 201, authoring.value.text()
    page.wait_for_url('**/teacher/#editor')
    page.locator('[data-word-action="pause"]').wait_for()
    for _ in range(100):
        if executed:
            break
        time.sleep(.02)
    assert len(executed) == 1
    source = api(page, '/source-documents/' + source_id)
    scope = source['confirmation']
    assert scope['include_full_text'] is False and scope['selected_node_ids'] == [selected_id], scope
    assert scope['audience'] == '本科生 · 进阶' and scope['course_title'] == '隔离验收课程', scope
    assert scope['learning_objectives'] == ['解释移动平均及其窗口选择']
    job = app.state.word_authoring_store.jobs[executed[0]]
    assert job['source_document_id'] == source_id and job['status'] == 'running', job
    page.screenshot(path=str(output / 'confirmed-editor.png'), full_page=True)
    report['checks'].append('Confirmation persists the chosen section/audience/objective and creates exactly one real authoring job; only its runtime is replaced.')
    report['limitations'].append('The Word runtime is a no-network stub left in running state; this check does not verify DSH generation, quality review or generated resources.')


def narration_checks(page, app, source_id: str, prepared: dict, output: Path, report: dict):
    page.locator('#teaching-nav a[href="#editor"]').click()
    page.locator('[data-source-id="' + source_id + '"]').click()
    page.locator('[data-course-action="go-narration"]').wait_for()
    page.locator('[data-course-action="go-narration"]').first.click()
    page.wait_for_url('**/teacher/#studio')
    page.locator('[data-nar-pick]').first.wait_for()
    section_id = page.locator('[data-nar-pick]').first.get_attribute('data-nar-pick')
    page.locator('[data-nar-pick]').first.check()
    page.locator('[data-nar-minutes]').select_option('2')
    with page.expect_response(lambda response: response.url.endswith('/narrations') and response.request.method == 'POST') as generated:
        page.locator('[data-nar-generate]').click()
    assert generated.value.status == 202, generated.value.text()
    page.locator('[data-nar-confirm]').wait_for(timeout=30000)
    sections = api(page, f'/source-documents/{source_id}/narration-sections')['items']
    selected = next(item for item in sections if item['section_block_id'] == section_id)
    record = selected['narration']
    assert record['status'] == 'review_required' and record['scene_count'] == 4, record
    assert record['dubbed'] == record['sentence_count'] == 8, record
    assert app.state.narration_gpt.prompts and app.state.narration_tts.calls
    page.screenshot(path=str(output / 'narration-review.png'), full_page=True)
    report['checks'].append('Actual editor→narration navigation generates one selected section through real APIs/jobs with synthetic script and silent speech providers; review is required.')
    with page.expect_response(lambda response: response.url.endswith('/confirm') and response.request.method == 'POST') as confirmed:
        page.locator('[data-nar-confirm]').click()
    assert confirmed.value.status == 200, confirmed.value.text()
    page.locator('[data-nar-video]').wait_for()
    sections = api(page, f'/source-documents/{source_id}/narration-sections')['items']
    assert next(item for item in sections if item['section_block_id'] == section_id)['narration']['status'] == 'ready'
    page.locator('.studio-actions a[href="#review"]').click()
    page.wait_for_url('**/teacher/#review')
    page.locator('#publish-public').wait_for()
    page.locator('#publish-public').check()
    if page.locator('[data-review-acknowledge]').count():
        page.locator('[data-review-acknowledge]').check()
    with page.expect_response(lambda response: response.url.endswith('/publish') and response.request.method == 'POST') as published_response:
        page.locator('[data-course-action="publish"]').click()
    assert published_response.value.status in {200, 201}, published_response.value.text()
    publication = published_response.value.json()
    assert publication['status'] == 'published' and publication['interactive_ready'], publication
    assert len(app.state.narration_gpt.prompts) == 1
    report['checks'].append('Teacher confirmation makes the narration ready; the real review/publish control writes a public version into the temporary database.')
    from sqlalchemy import select
    from app.models import PublishedCourse
    with app.state.session_factory() as db:
        saved = db.scalar(select(PublishedCourse).where(PublishedCourse.course_id == publication['course_id']))
        interactive = saved.lesson_json['interactive']
        assert interactive['wordSite'] == prepared['word_site']
        assert len(interactive['narrations']) == 1 and interactive['narrations'][0]['section_block_id'] == section_id
        assert len(interactive['narrations'][0]['scenes']) == 4
        assert all(sentence['audio_hash'] for scene in interactive['narrations'][0]['scenes'] for sentence in scene['sentences'])
    stored = api(page, f'/source-documents/{source_id}/publication')['publication']
    assert stored['version'] == publication['version']
    page.screenshot(path=str(output / 'published-course.png'), full_page=True)
    report['checks'].append('Saved immutable publication contains the prepared full website and the confirmed narration bound to its selected section; reload API returns the same version.')
    report['limitations'].append('Starts with a synthetic completed Word job; script and audio providers are local test fakes. Does not verify real DSH, voice quality, MP4 rendering or authenticated student playback.')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feature', required=True, choices=FEATURES)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    destination = Path(args.output)
    if not destination.is_absolute():
        parser.error('--output must be an absolute evidence directory')
    destination = destination.resolve()
    evidence_root = (PROJECT / 'artifacts/verification').resolve()
    protected = [(PROJECT / name).resolve() for name in ('backend', 'web', 'student', 'tools', 'docs', 'deploy', '.git', '.venv', 'node_modules')]
    if destination == PROJECT or any(destination == root or destination.is_relative_to(root) for root in protected) or (destination.is_relative_to(PROJECT) and not destination.is_relative_to(evidence_root)):
        parser.error('--output inside the project is restricted to artifacts/verification; source/data/runtime directories are protected')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        parser.error('--output already contains files; choose a fresh evidence directory')
    destination.mkdir(parents=True, exist_ok=True)
    report = {'passed': False, 'feature': args.feature,
              'scope': 'authenticated teacher UI and real isolated FastAPI/SQLite APIs with synthetic provider boundaries',
              'checks': [], 'limitations': [], 'errors': [],
              'denied_external_connections': [], 'denied_production_access': []}
    install_guard(report)
    try:
        import pytest
        import uvicorn
        from playwright.sync_api import sync_playwright
        sys.path[:0] = [str(PROJECT / 'backend'), str(PROJECT / 'backend/tests')]
        with TemporaryDirectory(prefix='jinke-auth-browser-') as temporary, pytest.MonkeyPatch.context() as patch:
            scratch = Path(temporary)
            configure_scratch(patch, scratch)
            from test_qmd_api import PASSWORD, workflow, sample_docx, ok
            # Importing create_app also creates an unused scratch default app.
            # Release its SQLite pool before Windows removes the scratch tree.
            from app.main import app as unused_default_app
            unused_default_app.state.engine.dispose()
            from app import dsh_runtime, word_authoring as wa
            # Keep the production capability composition, but replace both external
            # inspection boundaries. No inventory subprocess, Word/CLI probe or
            # ambient DSH configuration is relevant to these synthetic UI journeys.
            patch.setattr(dsh_runtime, 'inspect_runtime', lambda: {
                'installed': True, 'configured': True, 'configuration_readable': True,
                'model': 'synthetic-verification-only', 'missing_configuration': [], 'network_verified': False})
            patch.setattr(wa, 'inspect_readiness', lambda **_kwargs: {
                'assessment': 'synthetic_browser_fixture',
                'word_authoring': {'ready': True, 'checks': {}, 'missing_configuration': []},
                'limitations': ['Synthetic browser fixture prerequisites; no local runtime inventory, credentials or supplier connectivity was inspected.']})
            report['limitations'].append('DSH metadata and local Word runtime prerequisites are synthetic boundaries; these journeys do not inspect installed dependency inventories, Word/CLI availability or real supplier configuration.')
            executed = []

            async def no_network_runtime(store, job):
                executed.append(job['job_id'])
                store.update(job, status='running', stage='making', progress=0, detail='隔离验收运行时替身；没有调用模型')

            patch.setattr(wa, '_execute', no_network_runtime)
            fixture = workflow.__wrapped__(scratch, patch)
            workflow_value = next(fixture)
            app = workflow_value[0]
            server = None
            thread = None
            browser = None
            bound = None
            try:
                prepared = source_id = None
                if args.feature == 'narration-publication':
                    from test_word_course_bridge import completed
                    from test_narration import FakeGPT, FakeTTS
                    app, client, source_id, _, job, _ = completed(workflow_value)
                    app.state.word_authoring_store.update(job, stage='complete', progress=100)
                    prepared = ok(client.post(f"/word-authoring/jobs/{job['job_id']}/prepare-course"))
                    app.state.narration_gpt = FakeGPT()
                    app.state.narration_tts = FakeTTS()
                # Bind once and keep the socket reserved through server startup.
                bound = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                bound.bind(('127.0.0.1', 0))
                origin = 'http://127.0.0.1:' + str(bound.getsockname()[1])
                app.state.settings.allowed_origins.append(origin)
                app.state.settings.content_review_rules_path = None
                app.state.settings.model_price_table_path = None
                server = uvicorn.Server(uvicorn.Config(app, log_level='error'))
                thread = Thread(target=lambda: server.run(sockets=[bound]), daemon=True)
                thread.start()
                for _ in range(200):
                    if server.started or not thread.is_alive():
                        break
                    time.sleep(.05)
                assert server.started, 'Isolated backend did not start'
                unexpected = []
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(channel='msedge', headless=True)
                    context = browser.new_context(viewport={'width': 1500, 'height': 1000})

                    def local_only(route):
                        url = urlsplit(route.request.url)
                        if url.scheme in {'http', 'https'} and url.netloc != urlsplit(origin).netloc:
                            unexpected.append(route.request.url)
                            route.abort()
                        else:
                            route.continue_()

                    context.route('**/*', local_only)
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    page.on('pageerror', lambda error: report['errors'].append(str(error)))
                    if args.feature == 'account-administration':
                        account_checks(page, app, origin, destination, report, PASSWORD)
                    else:
                        login(page, origin, PASSWORD, report)
                        capabilities = api(page, '/word-authoring/capabilities')
                        assert capabilities['ready'] and capabilities['prerequisites_ready']
                        assert capabilities['assessment'] == 'synthetic_browser_fixture'
                        assert capabilities['network_verified'] is False
                        assert capabilities['checks'] == {} and capabilities['missing_configuration'] == []
                        report['checks'].append('The real Word capabilities API composes the synthetic inspection boundaries and reports network_verified=false without probing local runtimes or supplier configuration.')
                        if args.feature == 'textbook-confirmation':
                            textbook_checks(page, scratch, app, sample_docx, executed, destination, report)
                        else:
                            narration_checks(page, app, source_id, prepared, destination, report)
                    assert not unexpected, 'Unexpected browser network requests: ' + json.dumps(unexpected)
                    assert not report['errors'], report['errors']
                    assert not report['denied_external_connections'] and not report['denied_production_access']
                    report['checks'].append('No external browser/Python connections or production database, lesson data or secret-file access occurred.')
                    browser.close()
                    browser = None
                report['passed'] = True
            finally:
                if browser:
                    try:
                        browser.close()
                    except Exception:
                        pass
                if server:
                    server.should_exit = True
                if thread:
                    thread.join(timeout=10)
                    assert not thread.is_alive(), 'Isolated server did not stop'
                if bound:
                    bound.close()
                try:
                    next(fixture)
                except StopIteration:
                    pass
    except Exception as error:
        report['passed'] = False
        report['errors'].append(f'{type(error).__name__}: {error}')
        traceback.print_exc()
    finally:
        (destination / 'browser-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
