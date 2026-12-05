"""Student works through actual HTTP routes: submit, review, publish, sandboxed viewing. Disposable data only."""
import json

from sqlalchemy import select

from app.models import AuditLog, StudentWork, TenantMember
from app.student_works import SANDBOX_CSP, render_notebook
from test_m1 import PREFIX, error, ok, setup, student, teacher  # noqa: F401  (pytest fixture)

HTML = '<!doctype html><html><body><h1>咖啡价格</h1><script>document.cookie</script></body></html>'
NOTEBOOK = json.dumps({'nbformat': 4, 'nbformat_minor': 5, 'metadata': {}, 'cells': [
    {'cell_type': 'markdown', 'metadata': {}, 'source': ['# 外卖与降雨\n', '回归 **结果**']},
    {'cell_type': 'code', 'metadata': {}, 'execution_count': 1, 'source': 'print(1 + 1)',
     'outputs': [{'output_type': 'stream', 'name': 'stdout', 'text': ['2\n']},
                 {'output_type': 'display_data', 'metadata': {}, 'data': {'image/png': 'iVBORw0KGgo=', 'text/plain': '<Figure>'}}]},
]}, ensure_ascii=False)


def classroom(instructor, pupils, name='经济2401'):
    room = ok(instructor.write('/classrooms', {'name': name, 'term': '2026 秋'}))
    for pupil in pupils:
        ok(pupil.write('/classroom-join-requests', {'join_code': room['join_code']}))
    return room


def work(room, **changes):
    return {'classroom_id': room['id'], 'subject': 'economics', 'title': '校园咖啡涨价后，学生会换店吗？',
            'question': '拿铁从 14 元涨到 16 元，同学会不会换店？', 'method': '问卷 186 人，逐级报价',
            'findings': '18 元是拐点', 'file_name': 'coffee.html', 'content': HTML, **changes}


def test_submit_review_publish_and_view_in_sandbox(setup):
    app, _, admin, factory = setup
    instructor, profile = teacher(admin, factory, 'lin')
    with app.state.session_factory() as db:
        db.get(TenantMember, profile['member_id']).display_name = '林老师'
        db.commit()
    pupil, _ = student(admin, factory, '000101', '王小明')
    room = classroom(instructor, [pupil])

    listing = ok(pupil.get('/student/works'))
    assert listing['items'] == [] and listing['classrooms'] == [{'id': room['id'], 'name': '经济2401'}]
    key = 'submit-coffee-0001'
    created = ok(pupil.write('/student/works', work(room), key=key))
    assert created['status'] == 'pending' and created['type'] == 'HTML 互动演示' and created['revision'] == 1
    assert ok(pupil.write('/student/works', work(room), key=key))['id'] == created['id']  # retried, not duplicated
    assert len(ok(pupil.get('/student/works'))['items']) == 1

    # Not public before review.
    visitor = factory()
    assert ok(visitor.get('/public/gallery'))['items'] == []
    error(visitor.get(f"/public/gallery/{created['id']}/content"), 404, 'WORK_NOT_FOUND')

    queue = ok(instructor.get('/teacher/works'))
    assert queue['counts']['pending'] == 1 and queue['items'][0]['student_name'] == '王小明'
    preview = instructor.get(f"/teacher/works/{created['id']}/content")
    assert preview.status_code == 200 and preview.headers['content-security-policy'] == SANDBOX_CSP
    assert 'allow-same-origin' not in SANDBOX_CSP and '<h1>咖啡价格</h1>' in preview.text

    path = f"/teacher/works/{created['id']}/review"
    error(instructor.write(path, {'decision': 'approve', 'revision': 1}), 422, 'REVIEW_REQUIRED')
    error(instructor.write(path, {'decision': 'approve', 'revision': 9, 'highlight': '好'}), 409, 'WORK_CHANGED')
    approved = ok(instructor.write(path, {'decision': 'approve', 'revision': 1, 'featured': True,
                                          'highlight': '逐级报价定位了拐点', 'improve': '补充走读生样本'}))
    assert approved['status'] == 'approved' and approved['revision'] == 2

    public = ok(visitor.get('/public/gallery'))['items']
    assert len(public) == 1
    item = public[0]
    assert item['author'] == '王同学' and item['teacher'] == '林' and item['className'] == '经济2401'
    assert item['featured'] is True and item['review'] == {'highlight': '逐级报价定位了拐点', 'improve': '补充走读生样本'}
    assert '王小明' not in json.dumps(public, ensure_ascii=False) and 'student_member_id' not in item
    shown = visitor.get(f"/public/gallery/{item['id']}/content")
    assert shown.status_code == 200 and shown.headers['content-security-policy'].startswith('sandbox allow-scripts')
    original = visitor.get(f"/public/gallery/{item['id']}/file")
    assert original.status_code == 200 and original.headers['content-disposition'].startswith('attachment;')
    assert original.headers['x-content-type-options'] == 'nosniff' and 'text/html' not in original.headers['content-type']

    # Approved work is locked for the student; the teacher can take it down.
    error(pupil.write(f"/student/works/{created['id']}/withdraw", {'revision': 2}), 409, 'WORK_LOCKED')
    hidden = ok(instructor.write(path, {'decision': 'hide', 'revision': 2}))
    assert hidden['status'] == 'hidden' and ok(visitor.get('/public/gallery'))['items'] == []
    with app.state.session_factory() as db:
        actions = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.target_id == created['id']))]
    assert actions.count('student_work.reviewed') == 2 and 'student_work.submitted' in actions


def test_return_resubmit_withdraw_and_notebook(setup):
    _, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory, '000102', '陈一')
    room = classroom(instructor, [pupil])
    created = ok(pupil.write('/student/works', work(room, title='下雨天外卖会多吗', file_name='rain.ipynb', content=NOTEBOOK)))
    assert created['file_kind'] == 'ipynb'
    path = f"/teacher/works/{created['id']}/review"
    error(instructor.write(path, {'decision': 'return', 'revision': 1}), 422, 'REASON_REQUIRED')
    returned = ok(instructor.write(path, {'decision': 'return', 'revision': 1, 'reason': '请补充稳健标准误'}))
    mine = ok(pupil.get('/student/works'))['items'][0]
    assert mine['status'] == 'returned' and mine['return_reason'] == '请补充稳健标准误'
    update = {k: v for k, v in work(room).items() if k not in {'classroom_id', 'file_name', 'content'}}
    error(pupil.put(f"/student/works/{created['id']}", {**update, 'revision': 1}), 409, 'WORK_CHANGED')
    again = ok(pupil.put(f"/student/works/{created['id']}", {**update, 'revision': returned['revision']}))
    assert again['status'] == 'pending' and again['return_reason'] == '' and again['file_kind'] == 'ipynb'
    page = pupil.get(f"/student/works/{created['id']}/content")
    assert page.status_code == 200 and '<h1>外卖与降雨</h1>' in page.text and 'data:image/png;base64,' in page.text
    # Notebook code can be run in the visitor's browser; only the Python runtime's CDN and PyPI are reachable.
    assert 'id="nb-all"' in page.text and 'class="run"' in page.text
    csp = page.headers['content-security-policy']
    assert 'allow-same-origin' not in csp and "connect-src https://cdn.jsdelivr.net https://pypi.org https://files.pythonhosted.org;" in csp
    ok(pupil.write(f"/student/works/{created['id']}/withdraw", {'revision': again['revision']}))
    assert ok(pupil.get('/student/works'))['items'] == []
    assert ok(instructor.get('/teacher/works?status=all'))['items'] == []


def test_boundaries_between_classrooms_roles_and_files(setup):
    app, _, admin, factory = setup
    instructor, _ = teacher(admin, factory, 'teacher-a')
    other_teacher, _ = teacher(admin, factory, 'teacher-b')
    pupil, _ = student(admin, factory, '000103', '李二')
    outsider, _ = student(admin, factory, '000104', '赵三')
    room = classroom(instructor, [pupil])
    error(outsider.write('/student/works', work(room)), 403, 'CLASSROOM_REQUIRED')
    error(pupil.write('/student/works', work(room, file_name='slides.pptx')), 422, 'UNSUPPORTED_FILE')
    error(pupil.write('/student/works', work(room, file_name='bad.ipynb', content='{not json')), 422, 'INVALID_NOTEBOOK')
    error(pupil.write('/student/works', work(room, subject='physics')), 422, 'INVALID_WORK')
    error(pupil.write('/student/works', work(room, content='<p>' + 'x' * (4 * 1024 * 1024) + '</p>')), 413, 'WORK_TOO_LARGE')
    created = ok(pupil.write('/student/works', work(room)))
    error(other_teacher.get(f"/teacher/works/{created['id']}/content"), 404, 'WORK_NOT_FOUND')
    error(other_teacher.write(f"/teacher/works/{created['id']}/review", {'decision': 'return', 'revision': 1, 'reason': 'x'}), 404)
    assert ok(other_teacher.get('/teacher/works'))['items'] == []
    error(outsider.get(f"/student/works/{created['id']}/content"), 404, 'WORK_NOT_FOUND')
    error(pupil.write(f"/teacher/works/{created['id']}/review", {'decision': 'hide', 'revision': 1}), 403, 'ROLE_FORBIDDEN')
    error(instructor.get('/student/works'), 403, 'ROLE_FORBIDDEN')
    assert ok(admin.get('/teacher/works'))['counts']['pending'] == 1
    with app.state.session_factory() as db:
        assert db.scalar(select(StudentWork.file_size).where(StudentWork.id == created['id'])) == len(HTML.encode())


def test_native_work_preview_with_multiple_portal_cookies(setup):
    _, _, admin, factory = setup
    instructor, _ = teacher(admin, factory)
    pupil, _ = student(admin, factory)
    room = classroom(instructor, [pupil])
    html = ok(pupil.write('/student/works', work(room)))
    notebook = ok(pupil.write('/student/works', work(room, file_name='test.ipynb', content=NOTEBOOK)))
    # Native iframe/new-tab navigation sends cookies but no portal header or referrer.
    shared = factory().http
    for client in (admin, instructor, pupil):
        for cookie in client.http.cookies.jar:
            shared.cookies.set(cookie.name, cookie.value)
    for item, marker in ((html, '咖啡价格'), (notebook, '外卖与降雨')):
        for role in ('teacher', 'student'):
            url = PREFIX + f"/{role}/works/{item['id']}/content"
            view = shared.get(url)
            assert view.status_code == 200, view.text
            assert marker in view.text
            assert 'allow-same-origin' not in view.headers['content-security-policy']
            error(factory().http.get(url), 401, 'AUTH_REQUIRED')
        error(shared.get(PREFIX + f"/public/gallery/{item['id']}/content"), 404, 'WORK_NOT_FOUND')
    error(shared.get(PREFIX + '/auth/me'), 401, 'AUTH_PORTAL_REQUIRED')
    other_teacher, _ = teacher(admin, factory, 'different.teacher')
    for cookie in other_teacher.http.cookies.jar:
        shared.cookies.set(cookie.name, cookie.value)
    error(shared.get(PREFIX + f"/teacher/works/{html['id']}/content"), 404, 'WORK_NOT_FOUND')


def test_notebook_rendering_keeps_code_as_text():
    page = render_notebook(json.dumps({'cells': [{'cell_type': 'code', 'source': '<script>alert(1)</script>', 'outputs': [
        {'output_type': 'error', 'traceback': ['\x1b[31mValueError\x1b[0m: <b>']}]}]}))
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page and 'ValueError: &lt;b&gt;' in page and '\x1b' not in page


def _png(width=64, height=64):
    import os, struct, zlib
    raw = b''.join(b'\x00' + os.urandom(width * 3) for _ in range(height))
    chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def test_public_work_is_compressed_cached_and_charts_load_lazily(setup):
    import base64
    _, _, admin, factory = setup
    instructor, _ = teacher(admin, factory, 'speed')
    pupil, _ = student(admin, factory, '000105', '周五')
    room = classroom(instructor, [pupil])
    chart = base64.b64encode(_png()).decode()
    notebook = json.dumps({'nbformat': 4, 'nbformat_minor': 5, 'metadata': {}, 'cells': [
        {'cell_type': 'markdown', 'metadata': {}, 'source': '# 图表'},
        {'cell_type': 'code', 'metadata': {}, 'execution_count': 1, 'source': 'plot()', 'outputs': [
            {'output_type': 'display_data', 'metadata': {}, 'data': {'image/png': chart}}]}]})
    created = ok(pupil.write('/student/works', work(room, file_name='chart.ipynb', content=notebook)))
    ok(instructor.write(f"/teacher/works/{created['id']}/review", {'decision': 'approve', 'revision': 1, 'highlight': '清楚'}))
    visitor = factory()
    url = f"/public/gallery/{created['id']}/content"

    page = visitor.get(url, headers={'Accept-Encoding': 'gzip'})
    assert page.status_code == 200 and page.headers['content-encoding'] == 'gzip' and page.headers['cache-control'] == 'private, no-cache'
    assert chart not in page.text and 'loading="lazy" decoding="async" width="64" height="64"' in page.text
    assert "img-src 'self'" in page.headers['content-security-policy']
    again = visitor.get(url, headers={'If-None-Match': page.headers['etag']})
    assert again.status_code == 304 and not again.content

    src = page.text.split('src="/api/v1/public/gallery/', 1)[1].split('"', 1)[0]
    image = visitor.get('/public/gallery/' + src)
    assert image.status_code == 200 and image.content == base64.b64decode(chart)
    assert image.headers['content-type'] == 'image/png' and 'no-store' in image.headers['cache-control']
    assert image.headers['cross-origin-resource-policy'] == 'cross-origin'
    error(visitor.get(f"/public/gallery/{created['id']}/image/nope.png"), 404, 'WORK_NOT_FOUND')

    # Taken down: the page and its charts are no longer served, even to a browser that cached them.
    ok(instructor.write(f"/teacher/works/{created['id']}/review", {'decision': 'hide', 'revision': 2}))
    error(visitor.get(url, headers={'If-None-Match': page.headers['etag']}), 404, 'WORK_NOT_FOUND')
    error(visitor.get('/public/gallery/' + src), 404, 'WORK_NOT_FOUND')
    # The teacher's and student's own views still embed the chart inline and are compressed too.
    own = pupil.get(f"/student/works/{created['id']}/content", headers={'Accept-Encoding': 'gzip'})
    assert own.status_code == 200 and chart in own.text and own.headers['content-encoding'] == 'gzip'
