"""Isolated browser acceptance for the teacher glass workbench UI (2026-12-20).

Scope:
- Real isolated FastAPI/SQLite backend + real teacher login (teacher_a) through
  tools/verification/auth_browser_smoke.py helpers.
- /api/v1 business responses are fulfilled in-process by deterministic UI
  fixtures so long names, empty states, error states, six lesson tabs and the
  multi-class accuracy chart can be exercised without touching production data.

Run with the project virtualenv:
  python tools/verification/teacher_glass_ui_check.py --out-dir artifacts/verification/teacher-glass-v2/ui-browser
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import traceback
from urllib.parse import parse_qs, unquote, urlsplit

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from auth_browser_smoke import PROJECT, configure_scratch, install_guard, login  # noqa: E402

LONG_NAME = '周明远 · 计量经济学课程组（2026 秋季联合授课教师）'
LONG_LECTURE = '计量经济学基础（面板数据与政策评估）讲义与课堂案例汇编-2026年修订版.docx'
COURSE_PANEL_TITLE = '面板数据与政策评估：从固定效应到双重差分'
COURSE_DP_TITLE = '双重差分与合成控制'
WORD_TOKEN = 'A' * 43
WORD_URL = '/api/v1/word-course-assets/' + WORD_TOKEN + '/index.html'


def ago(days: float = 0) -> str:
    moment = datetime.now(timezone.utc) - timedelta(days=days)
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


CLASSES = [
    {'id': 'cls-a', 'name': '2026 秋季计量经济学一班', 'term': '2026 秋', 'members': 42, 'pending_count': 12},
    {'id': 'cls-b', 'name': '2026 秋季计量经济学二班 · 跨专业联合培养实验班（长名称）', 'term': '2026 秋', 'members': 36, 'pending_count': 0},
    {'id': 'cls-c', 'name': '2026 秋季计量经济学三班', 'term': '2026 秋', 'members': 28, 'pending_count': 0},
    {'id': 'cls-d', 'name': '2026 秋季计量经济学四班', 'term': '2026 秋', 'members': 31, 'pending_count': 0},
]


def make_source(sid, filename, status, titles, **extra):
    return {
        'id': sid, 'source_document_id': sid, 'filename': filename, 'status': status,
        'chapters': [{'title': title, 'level': 1} for title in titles],
        'created_at': '2026-12-18T03:00:00Z', 'updated_at': '2026-12-19T03:00:00Z', **extra,
    }


SOURCES = [
    make_source('s-progress', LONG_LECTURE, 'directory_confirmed',
                ['面板数据与政策评估：从固定效应到双重差分', '双重差分与合成控制', '固定效应模型的估计与检验']),
    make_source('s-draft1', '微观计量专题：工具变量与内生性（课堂讲义）.docx', 'resources_review_draft',
                ['工具变量与内生性']),
    make_source('s-failed', '计量经济学课程论文写作指导.docx', 'resources_review_draft',
                ['计量经济学课程论文写作'], latest_generation_job={'status': 'failed'}),
    make_source('s-ready1', '面板数据与政策评估（已发布定稿）.docx', 'resources_ready',
                ['面板数据与政策评估：从固定效应到双重差分', '双重差分与合成控制']),
    make_source('s-ready2', '双重差分与合成控制（已就绪）.docx', 'resources_ready', ['双重差分与合成控制']),
]
DELETED_SOURCES = [
    {'source_document_id': 's-deleted', 'filename': '旧版计量经济学讲义.docx', 'chapter_title': '旧版计量经济学讲义',
     'created_at': '2026-12-10T02:00:00Z'},
]
COURSES = [
    {'course_id': 'course-panel', 'title': COURSE_PANEL_TITLE, 'version': 'v20261218-3', 'sections': 8,
     'interactive_ready': True, 'subject': '计量经济学', 'updated_at': '2026-12-19T08:00:00Z', 'status': 'published'},
    {'course_id': 'course-dp', 'title': COURSE_DP_TITLE, 'version': 'v20261217-2', 'sections': 6,
     'interactive_ready': True, 'subject': '计量经济学', 'updated_at': '2026-12-18T08:00:00Z', 'status': 'published'},
    {'course_id': 'course-old', 'title': '旧版互动课程', 'version': 'v20261201-1', 'sections': 3,
     'interactive_ready': False, 'subject': '计量经济学', 'updated_at': '2026-12-01T08:00:00Z', 'status': 'published'},
]
PUBLICATIONS = {
    's-ready1': {'status': 'published', 'course_id': 'course-panel', 'version': 'v20261218-3',
                 'interactive_ready': True, 'title': COURSE_PANEL_TITLE},
}
PREVIEWS = {
    'course-panel': {'chapterTitle': '面板数据与政策评估', 'courseTitle': COURSE_PANEL_TITLE,
                     'blocks': [], 'resources': [], 'learningObjectives': [], 'published': True},
    'course-dp': {'chapterTitle': '双重差分与合成控制', 'courseTitle': COURSE_DP_TITLE, 'published': True,
                  'blocks': [], 'resources': [], 'learningObjectives': [], 'wordSite': {'url': WORD_URL}},
}
WORD_HTML = '<!doctype html><html><body><h1 id="word-course-marker">词课</h1></body></html>'
WORKS = {
    'id': 'work-1', 'title': '农村小额信贷对家庭消费的影响 · 课程作业', 'status': 'pending', 'revision': 1,
    'number': '2026-0912', 'entry': '农村小额信贷对家庭消费的影响', 'notes': '', 'files': [],
    'report': {'errors': [], 'warnings': [], 'secrets': [], 'excluded': [], 'domains': []}, 'domains': [],
    'source_note': '结课作业', 'source_checks': {}, 'versions': [], 'published_version_id': None, 'paused': False,
    'token': 't', 'offline_token': 'o', 'diff': {}, 'featured': False, 'subject': 'econometrics',
    'type': 'HTML 演示页', 'student_name': '林同学', 'classroom_name': '2026 秋季计量经济学一班',
    'submitted_at': '2026-12-19T08:00:00Z', 'file_kind': 'html', 'file_name': 'index.html', 'file_size': 2048,
    'question': '研究问题', 'method': '方法', 'findings': '发现', 'review': {'highlight': '', 'improve': ''},
    'return_reason': '',
}


def classes_for(state):
    deleted = set(state.get('deleted_class_ids') or ())
    rows = [dict(row) for row in CLASSES if row['id'] not in deleted]
    if state.get('empty'):
        return []
    if state.get('big_badges'):
        for row in rows:
            if row['id'] == 'cls-a':
                row['pending_count'] = 128
    return rows


def sources_for(state):
    if state.get('empty'):
        return []
    if state.get('only_published'):
        return [dict(SOURCES[3])]
    return [dict(row) for row in SOURCES]


def works_for(state, status):
    counts = {'pending': 12, 'approved': 4, 'returned': 1, 'hidden': 2}
    if state.get('big_badges'):
        counts['pending'] = 128
    if state.get('empty'):
        return [], {'pending': 0, 'approved': 0, 'returned': 0, 'hidden': 0}
    items = []
    if status == 'pending':
        items = [dict(WORKS)]
    else:
        row = dict(WORKS)
        row['status'] = status
        row['id'] = 'work-' + status
        row['title'] = '示例作品 · ' + status
        items = [row]
    return items, counts


def reading_payload():
    now = ago(0)
    courses = [
        {'id': 'course-panel', 'title': COURSE_PANEL_TITLE, 'version': 'v20261218-3',
         'sections': [{'id': 'sec-1', 'title': '固定效应模型'}, {'id': 'sec-2', 'title': '双重差分'}]},
        {'id': 'course-dp', 'title': COURSE_DP_TITLE, 'version': 'v20261217-2',
         'sections': [{'id': 'sec-3', 'title': 'DID 的基本设定'}, {'id': 'sec-4', 'title': '合成控制法'}]},
    ]
    sections = [
        {'section_id': 'sec-1', 'course_id': 'course-panel', 'course_title': COURSE_PANEL_TITLE, 'title': '固定效应模型', 'completed': 1, 'total': 4, 'percent': 25},
        {'section_id': 'sec-2', 'course_id': 'course-panel', 'course_title': COURSE_PANEL_TITLE, 'title': '双重差分', 'completed': 2, 'total': 4, 'percent': 50},
        {'section_id': 'sec-3', 'course_id': 'course-dp', 'course_title': COURSE_DP_TITLE, 'title': 'DID 的基本设定', 'completed': 1, 'total': 4, 'percent': 25},
        {'section_id': 'sec-4', 'course_id': 'course-dp', 'course_title': COURSE_DP_TITLE, 'title': '合成控制法', 'completed': 2, 'total': 4, 'percent': 50},
    ]
    names = ['林晓彤', '周明远（联合培养实验班 · 长姓名显示验证学生）', '陈嘉禾', '许文博']
    offsets = [3, 1, 5, None]
    completions = [3, 2, 1, 0]
    items = []
    for index, name in enumerate(names):
        items.append({
            'member_id': 'm' + str(index + 1), 'display_name': name, 'student_number': '20260' + str(index + 1),
            'completed': completions[index], 'total': 4, 'percent': completions[index] * 25,
            'updated_at': now if offsets[index] is not None else None,
            'first_record_at': ago(offsets[index]) if offsets[index] is not None else None,
            'current_section': sections[index]['title'], 'current_course': sections[index]['course_title'],
            'courses': [{'course_id': sections[index]['course_id'], 'title': sections[index]['course_title'],
                         'completed': completions[index], 'total': 4, 'percent': completions[index] * 25,
                         'updated_at': now, 'sections': []}],
        })
    return {
        'checked_at': now, 'capabilities': {'reading': True, 'assessments': True, 'experiments': False},
        'summary': {'members': 4, 'active_learners': 3, 'finished_learners': 1, 'content_completion_rate': 60,
                    'completed_sections': 6, 'total_sections': 10},
        'courses': courses, 'sections': sections, 'items': items,
    }


def assessment_payload(classroom_id):
    now = ago(0)
    if classroom_id == 'cls-b':
        course_accuracy = [
            {'course_id': 'course-panel', 'title': COURSE_PANEL_TITLE, 'question_count': 8, 'answered_learners': 4,
             'first_try_correct': 26, 'first_try_total': 32, 'first_try_accuracy': 81.25,
             'latest_correct': 29, 'latest_total': 32, 'latest_accuracy': 90.625},
            {'course_id': 'course-dp', 'title': COURSE_DP_TITLE, 'question_count': 6, 'answered_learners': 3,
             'first_try_correct': 15, 'first_try_total': 18, 'first_try_accuracy': 83.3333333333,
             'latest_correct': 16, 'latest_total': 18, 'latest_accuracy': 88.8888888889},
        ]
    else:
        course_accuracy = [
            {'course_id': 'course-panel', 'title': COURSE_PANEL_TITLE, 'question_count': 8, 'answered_learners': 5,
             'first_try_correct': 37, 'first_try_total': 40, 'first_try_accuracy': 92.5,
             'latest_correct': 39, 'latest_total': 40, 'latest_accuracy': 97.5},
            {'course_id': 'course-dp', 'title': COURSE_DP_TITLE, 'question_count': 6, 'answered_learners': 4,
             'first_try_correct': 18, 'first_try_total': 24, 'first_try_accuracy': 75.0,
             'latest_correct': 21, 'latest_total': 24, 'latest_accuracy': 87.5},
        ]
    return {
        'checked_at': now, 'capabilities': {'assessments': True},
        'summary': {'members': 4, 'participants': 3, 'participation_rate': 75, 'first_try_accuracy': 71.5,
                    'latest_accuracy': 84.2, 'completed_all_learners': 2, 'total_questions': 14,
                    'total_submissions': 9},
        'covered_courses': [{'title': COURSE_PANEL_TITLE}], 'uncovered_courses': [],
        'knowledge_points': [
            {'knowledge_point': '固定效应模型', 'first_try_accuracy': 66.7, 'latest_accuracy': 83.3,
             'answered_learners': 3, 'question_count': 6, 'low_sample': False},
            {'knowledge_point': '双重差分', 'first_try_accuracy': 75.0, 'latest_accuracy': 87.5,
             'answered_learners': 3, 'question_count': 8, 'low_sample': False},
        ],
        'questions': [
            {'stem_summary': '固定效应模型的主要优势是什么？', 'knowledge_point': '固定效应模型',
             'first_try_accuracy': 66.7, 'latest_accuracy': 83.3, 'answered_learners': 3,
             'option_counts': [{'option_index': 0, 'option_text': '控制不随时间变化的个体异质性', 'count': 2},
                               {'option_index': 1, 'option_text': '消除所有测量误差', 'count': 1}], 'options': []},
            {'stem_summary': '平行趋势假设的含义是？', 'knowledge_point': '双重差分',
             'first_try_accuracy': 75.0, 'latest_accuracy': 87.5, 'answered_learners': 3,
             'option_counts': [{'option_index': 0, 'option_text': '无处理时两组趋势一致', 'count': 3},
                               {'option_index': 1, 'option_text': '两组水平相同', 'count': 0}], 'options': []},
        ],
        'items': [
            {'member_id': 'm1', 'display_name': '林晓彤', 'student_number': '2026001', 'answered_questions': 14,
             'total_questions': 14, 'first_try_accuracy': 78.6, 'latest_accuracy': 92.9, 'weak_points': ['双重差分'],
             'last_submitted_at': now, 'question_details': []},
            {'member_id': 'm2', 'display_name': '周明远（联合培养实验班 · 长姓名显示验证学生）', 'student_number': '2026002',
             'answered_questions': 8, 'total_questions': 14, 'first_try_accuracy': 62.5, 'latest_accuracy': 75.0,
             'weak_points': ['固定效应模型'], 'last_submitted_at': now, 'question_details': []},
            {'member_id': 'm3', 'display_name': '陈嘉禾', 'student_number': '2026003', 'answered_questions': 6,
             'total_questions': 14, 'first_try_accuracy': 50.0, 'latest_accuracy': 66.7, 'weak_points': [],
             'last_submitted_at': now, 'question_details': []},
        ],
        'course_accuracy': course_accuracy,
    }


def mock_api(rest, query, state):
    """Return (status, payload) for the synthetic /api/v1 GET endpoints, or None for pass-through."""
    method_path = rest
    if method_path == '/classrooms':
        if state.get('fail_classes'):
            return 500, {'detail': '验收用临时错误'}
        return 200, {'items': classes_for(state)}
    if method_path.startswith('/classrooms/'):
        parts = method_path.strip('/').split('/')
        if len(parts) == 3 and parts[2] == 'learning-analytics':
            return 200, reading_payload()
        if len(parts) == 4 and parts[3] == 'assessments':
            return 200, assessment_payload(parts[1])
    if method_path == '/source-documents':
        deleted = (query.get('deleted') or [''])[0] in ('true', '1')
        if deleted:
            if state.get('empty'):
                return 200, {'items': []}
            return 200, {'items': DELETED_SOURCES}
        return 200, {'items': sources_for(state)}
    if method_path.startswith('/source-documents/') and method_path.endswith('/publication'):
        sid = method_path.split('/')[2]
        return 200, {'publication': PUBLICATIONS.get(sid)}
    if method_path == '/teacher/published-courses':
        if state.get('empty'):
            return 200, {'items': []}
        return 200, {'items': COURSES}
    if method_path.startswith('/teacher/published-courses/') and method_path.endswith('/preview'):
        cid = unquote(method_path.split('/')[3])
        return 200, PREVIEWS.get(cid, PREVIEWS['course-panel'])
    if method_path == '/teacher/works':
        status = (query.get('status') or ['pending'])[0]
        items, counts = works_for(state, status)
        return 200, {'items': items, 'counts': counts}
    if method_path.startswith('/teacher/works/') and method_path.endswith('/bundle'):
        wid = method_path.split('/')[3]
        row = dict(WORKS)
        if wid.startswith('work-') and wid != 'work-1':
            row['status'] = wid[5:]
            row['id'] = wid
        return 200, row
    if method_path.startswith('/source-documents/') and method_path.endswith('/narration-sections'):
        sid = method_path.split('/')[2]
        return 200, {
            'items': [
                {'section_block_id': 'sec-1', 'title': '1.1 面板数据结构与固定效应', 'level': 2, 'characters': 1420, 'formulas': 3, 'figures': 1, 'tables': 1, 'experiments': 1,
                 'narration': {'narration_id': f'nar-{sid}-1', 'status': 'ready', 'status_label': '已确认', 'sentence_count': 6, 'dubbed': 6, 'stale': False}},
                {'section_block_id': 'sec-2', 'title': '1.2 双重差分模型与平行趋势检验', 'level': 2, 'characters': 1680, 'formulas': 4, 'figures': 2, 'tables': 0, 'experiments': 1,
                 'narration': {'narration_id': f'nar-{sid}-2', 'status': 'review_required', 'status_label': '待确认', 'sentence_count': 5, 'dubbed': 5, 'stale': False}},
                {'section_block_id': 'sec-3', 'title': '1.3 政策评估实证案例拆解', 'level': 3, 'characters': 980, 'formulas': 0, 'figures': 1, 'tables': 1, 'experiments': 0,
                 'narration': None},
            ],
            'voice_options': [{'id': 'longxiaochun_v2', 'label': '晓春（温和女声）'}, {'id': 'longcheng_v2', 'label': '程师（沉稳男声）'}],
            'tts_ready': True,
            'shared_voice': {'voice': 'longxiaochun_v2', 'shared_with_tutor': True},
        }
    if method_path == '/narration-auto-redo':
        return 200, {'auto_redo': True, 'this_month': {'events': 1, 'sections': 2}, 'warning': None, 'events': []}
    if method_path.startswith('/source-documents/') and method_path.endswith('/teaching-video-jobs'):
        return 200, {'items': []}
    if method_path == '/teaching-video-capability':
        return 200, {'ready': True, 'judge': True, 'default_voice': 'longxiaochun_v2', 'voices': [{'id': 'longxiaochun_v2', 'label': '晓春（温和女声）'}]}
    if method_path == '/teaching-video-jobs':
        return 200, {'items': []}
    if method_path == '/generation-capabilities':
        return 200, {}
    return None


def teacher_account_patch(app, display_name):
    from sqlalchemy import select
    from app.models import TenantMember, UserAccount
    with app.state.session_factory() as session:
        account = session.scalar(select(UserAccount).where(UserAccount.login_name == 'teacher_a'))
        assert account is not None, 'isolated teacher_a account missing'
        member = session.scalar(select(TenantMember).where(TenantMember.user_id == account.id))
        assert member is not None, 'isolated teacher_a membership missing'
        member.display_name = display_name
        session.commit()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', '--out-dir', dest='output', required=True, help='fresh evidence directory; relative paths resolve from the project root')
    args = parser.parse_args()
    destination = Path(args.output)
    if not destination.is_absolute():
        destination = PROJECT / destination
    destination = destination.resolve()
    evidence_root = (PROJECT / 'artifacts/verification').resolve()
    protected = [(PROJECT / name).resolve() for name in ('backend', 'web', 'student', 'tools', 'docs', 'deploy', '.git', '.venv', 'node_modules')]
    if destination == PROJECT or any(destination == root or destination.is_relative_to(root) for root in protected) or (destination.is_relative_to(PROJECT) and not destination.is_relative_to(evidence_root)):
        parser.error('--output/--out-dir inside the project is restricted to artifacts/verification')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        parser.error('--output/--out-dir already contains files; choose a fresh evidence directory')
    destination.mkdir(parents=True, exist_ok=True)
    report = {
        'passed': False, 'feature': 'teacher-glass-ui',
        'scope': 'authenticated teacher UI in an isolated SQLite/FastAPI instance; /api/v1 business responses are deterministic browser fixtures; long names, empty/error states, six lesson tabs, review tabs, analytics tabs and multi-class accuracy curves are exercised without production data',
        'checks': [], 'limitations': [
            'UI 验证使用隔离 SQLite 与浏览器内网络 fixture：/api/v1 业务数据由确定性夹具提供，真实后端仅负责登录、/auth/me 与静态资源；未使用正式数据。',
            '教师显示名称为测试临时改为长姓名（隔离库），不涉及正式库。',
            'auth_browser_smoke 已记录的管理台 account-administration 既有管理表单前置阻断未修改管理台；本脚本仅确认非教师入口不加载 teacher-glass.css。',
        ],
        'errors': [], 'denied_external_connections': [], 'denied_production_access': [],
        'screenshots': [],
    }
    install_guard(report)
    try:
        import pytest
        import uvicorn
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
        sys.path[:0] = [str(PROJECT / 'backend'), str(PROJECT / 'backend/tests')]
        with TemporaryDirectory(prefix='jinke-teacher-glass-') as temporary, pytest.MonkeyPatch.context() as patch:
            scratch = Path(temporary)
            configure_scratch(patch, scratch)
            from test_qmd_api import PASSWORD, workflow
            from app import dsh_runtime, word_authoring as wa
            patch.setattr(dsh_runtime, 'inspect_runtime', lambda: {
                'installed': True, 'configured': True, 'configuration_readable': True,
                'model': 'synthetic-verification-only', 'missing_configuration': [], 'network_verified': False})
            patch.setattr(wa, 'inspect_readiness', lambda **_kwargs: {
                'assessment': 'synthetic_browser_fixture',
                'word_authoring': {'ready': True, 'checks': {}, 'missing_configuration': []},
                'limitations': ['Synthetic browser fixture prerequisites only.']})

            async def no_network_runtime(store, job):
                store.update(job, status='running', stage='making', progress=0, detail='隔离验收运行时替身；没有调用模型')

            patch.setattr(wa, '_execute', no_network_runtime)
            fixture = workflow.__wrapped__(scratch, patch)
            app = next(fixture)[0]
            server = None
            thread = None
            browser = None
            bound = None
            try:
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
                    time.sleep(0.05)
                assert server.started, 'Isolated backend did not start'

                state = {'empty': False, 'only_published': False, 'big_badges': False, 'fail_classes': False, 'deleted_class_ids': []}
                requests_log = []
                unexpected = []
                origin_netloc = urlsplit(origin).netloc

                def router(route):
                    request = route.request
                    url = urlsplit(request.url)
                    if url.scheme in {'http', 'https'} and url.netloc != origin_netloc:
                        unexpected.append(request.url)
                        report['denied_external_connections'].append(request.url)
                        route.abort()
                        return
                    path = url.path
                    requests_log.append((request.method, path + ('?' + url.query if url.query else '')))
                    if request.method == 'DELETE' and path.startswith('/api/v1/classrooms/'):
                        cid = unquote(path[len('/api/v1/classrooms/'):])
                        found = next((c for c in classes_for(state) if c['id'] == cid), None)
                        if not found:
                            route.fulfill(status=404, content_type='application/json; charset=utf-8',
                                          body=json.dumps({'code': 'CLASSROOM_NOT_FOUND', 'message': '班级不存在或你没有管理权限。'}, ensure_ascii=False))
                            return
                        state.setdefault('deleted_class_ids', []).append(cid)
                        route.fulfill(status=200, content_type='application/json; charset=utf-8',
                                      body=json.dumps({'classroom_id': cid, 'classroom_name': found['name'], 'status': 'deleted'}, ensure_ascii=False))
                        return
                    if request.method == 'GET' and path.startswith('/api/v1/'):
                        rest = path[len('/api/v1'):]
                        if rest.startswith('/word-course-assets/') and rest.endswith('.html'):
                            route.fulfill(status=200, content_type='text/html; charset=utf-8', body=WORD_HTML)
                            return
                        result = mock_api(rest, parse_qs(url.query), state)
                        if result is not None:
                            status, payload = result
                            route.fulfill(status=status, content_type='application/json; charset=utf-8',
                                          body=json.dumps(payload, ensure_ascii=False))
                            return
                        if rest == '/auth/me':
                            route.continue_()
                            return
                        route.fulfill(status=404, content_type='application/json; charset=utf-8',
                                      body=json.dumps({'detail': 'UI fixture has no route for ' + rest}, ensure_ascii=False))
                        return
                    route.continue_()

                def check(condition, message):
                    if not condition:
                        raise AssertionError(message)
                    report['checks'].append(message)

                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(channel='msedge', headless=True)
                    context = browser.new_context(viewport={'width': 1440, 'height': 900})
                    context.route('**/*', router)
                    page = context.new_page()
                    page.set_default_timeout(15000)
                    page.on('pageerror', lambda error: report['errors'].append(str(error)))

                    def settle(ms=300):
                        page.wait_for_timeout(ms)

                    def shot(name, full=True):
                        path = destination / name
                        page.screenshot(path=str(path), full_page=full, animations='disabled')
                        report['screenshots'].append(name)

                    def js(script, arg=None):
                        if arg is None:
                            return page.evaluate(script)
                        return page.evaluate(script, arg)

                    def wait_for_js(condition, timeout=15000):
                        # Pass a real arrow function: string expressions are evaluated with eval and CSP blocks unsafe-eval.
                        return page.wait_for_function('() => (' + condition + ')', timeout=timeout)

                    def overflow():
                        return js("""() => {
                          const w=window.innerWidth, offenders=[];
                          const sidebar=document.querySelector('#sidebar');
                          const sidebarOpen=!!sidebar && sidebar.classList.contains('open');
                          for(const el of document.body.querySelectorAll('*')){
                            const r=el.getBoundingClientRect();
                            if(r.width<=0 || r.height<=0) continue;
                            if(r.right<=w+1) continue;
                            const cs=getComputedStyle(el);
                            if(cs.position==='fixed' || cs.visibility==='hidden' || cs.display==='none') continue;
                            if(el.closest('#sidebar') && !sidebarOpen) continue;
                            const path=[]; let p=el;
                            for(let i=0;i<5&&p&&p!==document.body;i++){
                              path.push(p.tagName.toLowerCase()+(p.id?'#'+p.id:'')+(p.classList&&p.classList.length?'.'+[...p.classList].slice(0,3).join('.'):''));
                              p=p.parentElement;
                            }
                            offenders.push({path:path.join(' < '), l:Math.round(r.left), r:Math.round(r.right), w:Math.round(r.width), sw:el.scrollWidth, cw:el.clientWidth, text:el.childElementCount===0?(el.textContent||'').trim().slice(0,40):''});
                          }
                          return {doc: document.documentElement.scrollWidth - window.innerWidth, body: document.body.scrollWidth - window.innerWidth, offenders: offenders.slice(0,16)};
                        }""")

                    def no_doc_overflow(label):
                        observed = overflow()
                        report.setdefault('overflow_probes', {})[label] = observed
                        if observed['doc'] > 1:
                            raise AssertionError(label + f'（documentElement.scrollWidth 超出 {observed["doc"]}px；越界元素：{json.dumps(observed["offenders"], ensure_ascii=False)}）')
                        report['checks'].append(label)

                    def axis_bounds(selector, label):
                        observed = js("""(sel) => {
                          const stage=document.querySelector(sel); if(!stage) return null;
                          const sr=stage.getBoundingClientRect();
                          const texts=[...stage.querySelectorAll('.tg-axis-text')].map(t=>{const b=t.getBoundingClientRect(); return {text:t.textContent, l:b.left, r:b.right, w:b.width, h:b.height, anchor:t.getAttribute('text-anchor'), x:t.getAttribute('x'), y:t.getAttribute('y')};});
                          return {stage:{l:sr.left,r:sr.right,w:sr.width}, texts};
                        }""", selector)
                        if observed is None:
                            check(False, f'{label}: 找不到图表舞台 {selector}')
                            return None
                        outside = [t for t in observed['texts'] if t['l'] < observed['stage']['l'] - 0.5 or t['r'] > observed['stage']['r'] + 0.5]
                        report.setdefault('axis_bounds', {})[label] = {
                            'stage': observed['stage'],
                            'offenders': outside,
                            'texts': [{'text': t['text'], 'l': round(t['l'], 1), 'r': round(t['r'], 1), 'anchor': t['anchor'], 'x': t['x']} for t in observed['texts']],
                        }
                        check(len(observed['texts']) >= 5 and not outside, f'{label}: 全部 {len(observed["texts"])} 个 .tg-axis-text 的左右边界均落在 .tg-chart-stage 水平范围内')
                        return observed

                    login(page, origin, PASSWORD, report)
                    teacher_account_patch(app, LONG_NAME)
                    page.reload(wait_until='domcontentloaded')
                    page.wait_for_selector('.tg-home')
                    settle(600)

                    # ---------- 1. desktop expanded dashboard ----------
                    metrics = js("""() => {
                      const b=getComputedStyle(document.body), shell=getComputedStyle(document.querySelector('.app-shell'));
                      const item=document.querySelector('#teaching-nav .nav-item.active')||document.querySelector('#teaching-nav .nav-item');
                      const r=item.getBoundingClientRect(), cs=getComputedStyle(item);
                      const profile=document.querySelector('#profile-button');
                      const hero=document.querySelector('.tg-hero-card h1'), card=document.querySelector('.tg-hero-card');
                      const hr=hero?hero.getBoundingClientRect():null, cr=card?card.getBoundingClientRect():null;
                      const pr=profile?profile.getBoundingClientRect():null, nr=document.querySelector('#profile-name')?.getBoundingClientRect();
                      return {
                        bodyBg:b.backgroundColor, rootGreen:getComputedStyle(document.documentElement).getPropertyValue('--green').trim(),
                        glassSheet:[...document.styleSheets].some(s=>(s.href||'').includes('teacher-glass.css')),
                        teachCount:document.querySelectorAll('#teaching-nav .nav-item').length,
                        manageCount:document.querySelectorAll('#management-nav .nav-item').length,
                        accountNavCount:document.querySelectorAll('#management-nav a[href="#account"]').length,
                        helpCount:document.querySelectorAll('#help-button').length,
                        itemH:r.height, itemW:r.width, radius:cs.borderRadius, itemBg:cs.backgroundColor,
                        navItems:[...document.querySelectorAll('#sidebar .nav-item')].map(i=>{const s=getComputedStyle(i);return {id:i.id||'',text:(i.textContent||'').replace(/\\s+/g,' ').trim(),svg:(i.querySelector('svg')?.innerHTML||'').trim(),active:i.classList.contains('active'),bg:s.backgroundColor,color:s.color,weight:s.fontWeight,shadow:s.boxShadow};}),
                        sidebarBg:getComputedStyle(document.querySelector('#sidebar')).backgroundColor,
                        sidebarBgImg:getComputedStyle(document.querySelector('#sidebar')).backgroundImage,
                        shellBg:shell.backgroundColor,
                        shellBgImg:shell.backgroundImage,
                        shellTrans:shell.transitionProperty,
                        stageBg:getComputedStyle(document.querySelector('#page-content')).backgroundColor,
                        stageBgImg:getComputedStyle(document.querySelector('#page-content')).backgroundImage,
                        sidebarBackdrop:getComputedStyle(document.querySelector('#sidebar')).backdropFilter,
                        topbarBackdrop:getComputedStyle(document.querySelector('.topbar')).backdropFilter,
                        contentBackdrop:getComputedStyle(document.querySelector('#page-content')).backdropFilter,
                        profileInBottom:!!profile?.closest('.sidebar-bottom'), profileInTopbar:!!profile?.closest('.topbar'),
                        sidebarNote:document.querySelectorAll('.sidebar-note').length,
                        topLinks:[...document.querySelectorAll('.topbar a[href^="#"]')].filter(a=>!a.closest('.breadcrumb')).length,
                        topNavBlocks:document.querySelectorAll('.topbar nav, .topbar .nav-item').length,
                        shellBackdrop:shell.backdropFilter, shellTransform:shell.transform,
                        overflow:document.documentElement.scrollWidth-window.innerWidth,
                        resumeCards:document.querySelectorAll('.tg-resume-card').length,
                        resumeOpen:document.querySelectorAll('.tg-resume-card [data-lesson-open]').length,
                        resumeReview:document.querySelectorAll('.tg-resume-card [data-lesson-review]').length,
                        kpiCount:document.querySelectorAll('.tg-kpi-chip').length,
                        connection:document.querySelector('#connection-label')?.textContent||'',
                        profileName:document.querySelector('#profile-name')?.textContent||'',
                        hero:hero?hero.textContent:'',
                        profileRightDelta:(pr&&nr)?nr.right-pr.right:null,
                        heroRightDelta:(hr&&cr)?hr.right-cr.right:null,
                        sidebarWidth:document.querySelector('#sidebar').getBoundingClientRect().width,
                      };
                    }""")
                    check(metrics['bodyBg'] == 'rgb(246, 247, 242)', 'body 原底色保留：#F6F7F2 → rgb(246, 247, 242)')
                    check(metrics['rootGreen'] == '#37715d', 'theme-jinke.css 原始 --green 青瓷令牌保留 #37715d')
                    check(metrics['glassSheet'], 'teacher-glass.css 已在教师页加载')
                    check(metrics['teachCount'] == 3 and metrics['manageCount'] == 6 and metrics['accountNavCount'] == 0, '侧栏导航结构：教学 3 项（含「智慧讲解agent」）+ 管理 6 项（已移除重复的账号设置导航项）')
                    check(len({n['svg'] for n in metrics['navItems'] if n['svg']}) == len(metrics['navItems']), '左侧栏 9 个导航项图标互不重复')
                    check(metrics['helpCount'] == 0, '左侧栏底部「使用说明」按钮已移除')
                    check(abs(metrics['itemH'] - 44) <= 1 and abs(metrics['itemW'] - metrics['sidebarWidth']) < 40, '导航项为 44px 高胶囊')
                    check(metrics['radius'] == '999px' and '255, 255, 255' in metrics['itemBg'], '当前激活导航胶囊为半圆纯白底')
                    active_nav = [n for n in metrics['navItems'] if n['active']]
                    idle_nav = [n for n in metrics['navItems'] if not n['active']]
                    report['nav_style_diag'] = {'active': active_nav, 'idle': [{k: n[k] for k in ('id', 'text', 'bg', 'color', 'weight', 'shadow')} for n in idle_nav]}
                    check(len(active_nav) == 1 and '教学工作台' in active_nav[0]['text'] and active_nav[0]['bg'] == 'rgba(255, 255, 255, 0.96)' and active_nav[0]['color'] == 'rgb(43, 90, 74)' and active_nav[0]['weight'] == '650' and active_nav[0]['shadow'] != 'none', '展开侧栏：仅当前导航项 .active 为 96% 悬浮纯白胶囊、青瓷墨字、650 字重与胶囊阴影')
                    check(len(idle_nav) == 8 and all(n['bg'] == 'rgba(0, 0, 0, 0)' and n['color'] == 'rgb(54, 74, 65)' and n['weight'] == '500' and n['shadow'] == 'none' for n in idle_nav), '展开侧栏：其余 8 个未选中 .nav-item 全部透明底、--tg-ink-2、500 字重、无阴影')
                    check(metrics['sidebarBg'] == 'rgb(188, 223, 203)' and metrics['sidebarBgImg'] == 'none', '左侧导航栏为纯色 #BCDFCB（无渐变）')
                    check(metrics['shellBg'] == 'rgb(255, 255, 255)' and metrics['shellBgImg'] == 'none' and metrics['stageBg'] == 'rgb(255, 255, 255)' and metrics['stageBgImg'] == 'none', '右侧工作台为纯白底色（无渐变）')
                    check('grid-template-columns' in metrics['shellTrans'], '左侧栏展开/收起启用 grid-template-columns 平滑动效')
                    check(all('blur' in metrics[key] for key in ('sidebarBackdrop', 'topbarBackdrop', 'contentBackdrop')), '支持毛玻璃的环境下侧栏、顶栏与内容舞台启用 backdrop-filter（@supports 渐进增强生效）')
                    page.locator('#sidebar .nav-item:not(.active)').first.hover()
                    settle(340)
                    hover_nav = js("""() => {
                      const hovered=document.querySelector('#sidebar .nav-item:not(.active)');
                      const active=document.querySelector('#sidebar .nav-item.active');
                      const hs=getComputedStyle(hovered), as=getComputedStyle(active);
                      return {hoverBg:hs.backgroundColor,hoverColor:hs.color,hoverWeight:hs.fontWeight,hoverShadow:hs.boxShadow,
                        activeBg:as.backgroundColor,activeColor:as.color,activeCount:document.querySelectorAll('#sidebar .nav-item.active').length};
                    }""")
                    check(hover_nav['hoverBg'] == 'rgba(255, 255, 255, 0.62)' and hover_nav['hoverColor'] == 'rgb(22, 38, 32)' and hover_nav['hoverWeight'] == '500' and hover_nav['hoverShadow'] == 'none' and hover_nav['activeBg'] == 'rgba(255, 255, 255, 0.96)' and hover_nav['activeColor'] == 'rgb(43, 90, 74)' and hover_nav['activeCount'] == 1, '侧栏悬停态：未选中项呈 62% 透明白底、--tg-ink-1、500 字重且不抢激活态；激活项保持唯一 96% 白胶囊')
                    page.mouse.move(1100, 420)
                    settle(320)
                    check(js("() => getComputedStyle(document.querySelector('#sidebar .nav-item:not(.active)')).backgroundColor") == 'rgba(0, 0, 0, 0)', '移出后未选中导航项恢复透明')
                    check(metrics['profileInBottom'] and not metrics['profileInTopbar'], '#profile-button 已沉底 .sidebar-bottom 且不在顶栏')
                    check(metrics['sidebarNote'] == 0, '.sidebar-note 已移除')
                    check(metrics['topLinks'] == 0 and metrics['topNavBlocks'] == 0, '顶栏无重复导航链接')
                    check(metrics['shellBackdrop'] == 'none' and metrics['shellTransform'] == 'none', '.app-shell 的 backdrop-filter / transform 为 none（避免 fixed 祖先陷阱）')
                    check(metrics['overflow'] <= 1, '1440×900 首页无横向溢出')
                    check(metrics['resumeCards'] == 1 and metrics['resumeOpen'] >= 1 and metrics['resumeReview'] >= 1, '有可续做教材时展示暖杏续做卡与双按钮')
                    check(metrics['kpiCount'] == 4, '首页 4 个 Bento KPI 数据块')
                    check('教师空间' in metrics['connection'] and '已连接' in metrics['connection'], '#connection-label 文案保持「教师空间 · 已连接」')
                    check(metrics['profileName'] == LONG_NAME, '长姓名完整渲染在侧栏底部')
                    check(metrics['profileRightDelta'] is not None and metrics['profileRightDelta'] <= 1, '超长姓名不溢出侧栏胶囊')
                    check(metrics['heroRightDelta'] is not None and metrics['heroRightDelta'] <= 1, '超长姓名的主标题不溢出 hero 卡')
                    shot('dashboard-1440-expanded.png')
                    report['checks'].append('截图 dashboard-1440-expanded.png（1440×900，展开态，长姓名/长课名）')

                    # ---------- 2. sidebar collapsed and multi-viewport ----------
                    page.click('#sidebar-toggle')
                    page.wait_for_selector('.app-shell[data-sidebar="collapsed"]')
                    settle(450)
                    collapsed = js("""() => {
                      const items=[...document.querySelectorAll('#teaching-nav .nav-item, #management-nav .nav-item')];
                      return {count:items.length, sizes:items.map(i=>{const r=i.getBoundingClientRect();return [Math.round(r.width),Math.round(r.height)];}),
                        states:items.map(i=>{const s=getComputedStyle(i);return {active:i.classList.contains('active'),bg:s.backgroundColor,color:s.color,weight:s.fontWeight,shadow:s.boxShadow,radius:s.borderRadius};}),
                        hiddenTexts:items.filter(i=>{const t=i.querySelector('.nav-text'); if(!t)return false; const cs=getComputedStyle(t); return cs.display==='none'||parseFloat(cs.opacity)<=0.01||t.getBoundingClientRect().width<=1;}).length,
                        toggleTrans:getComputedStyle(document.querySelector('#sidebar-toggle > span')).transform,
                        overflow:document.documentElement.scrollWidth-window.innerWidth,
                        sidebarW:document.querySelector('#sidebar').getBoundingClientRect().width};
                    }""")
                    check(all(abs(w - h) <= 1 and abs(w - 44) <= 1 for w, h in collapsed['sizes']) and collapsed['count'] == 9, '折叠侧栏：全部 9 个导航项成为 44×44 正圆徽章')
                    check(collapsed['hiddenTexts'] == collapsed['count'], '折叠侧栏：文字标签平滑隐去、仅保留图标徽章')
                    check(collapsed['toggleTrans'] != 'none', '折叠侧栏：收起/展开箭头平滑旋转动效生效')
                    active_collapsed = [n for n in collapsed['states'] if n['active']]
                    idle_collapsed = [n for n in collapsed['states'] if not n['active']]
                    report['collapsed_nav_diag'] = {'active': active_collapsed, 'idle': [{k: n[k] for k in ('bg', 'color', 'weight', 'shadow', 'radius')} for n in idle_collapsed]}
                    check(len(active_collapsed) == 1 and active_collapsed[0]['bg'] == 'rgba(255, 255, 255, 0.96)' and active_collapsed[0]['shadow'] != 'none' and active_collapsed[0]['weight'] == '650' and active_collapsed[0]['radius'] == '999px', '折叠侧栏：仅当前 .active 为 96% 白圆底（带阴影、650 字重、全圆角）')
                    check(len(idle_collapsed) == 8 and all(n['bg'] == 'rgba(0, 0, 0, 0)' and n['shadow'] == 'none' and n['weight'] == '500' for n in idle_collapsed), '折叠侧栏：其余 8 个未选中图标透明无阴影（不再全部白圆底）')
                    check(collapsed['overflow'] <= 1, '折叠态无横向溢出')
                    shot('dashboard-1440-collapsed.png')
                    report['checks'].append('截图 dashboard-1440-collapsed.png（1440×900，折叠态正圆徽章）')
                    page.click('#sidebar-toggle')
                    wait_for_js("document.querySelector('.app-shell').dataset.sidebar !== 'collapsed'")
                    settle(400)

                    for width, height, fold in [(1280, 800, True), (1024, 768, False)]:
                        page.set_viewport_size({'width': width, 'height': height})
                        settle(450)
                        js("() => window.scrollTo(0, 0)")
                        overflow_now = overflow()
                        check(overflow_now['doc'] <= 1, f'{width}×{height} 展开态无横向溢出')
                        shot(f'dashboard-{width}-expanded.png')
                        if fold:
                            page.click('#sidebar-toggle')
                            page.wait_for_selector('.app-shell[data-sidebar="collapsed"]')
                            settle(420)
                            check(overflow()['doc'] <= 1, f'{width}×{height} 折叠态无横向溢出')
                            shot(f'dashboard-{width}-collapsed.png')
                            page.click('#sidebar-toggle')
                            wait_for_js("document.querySelector('.app-shell').dataset.sidebar !== 'collapsed'")
                            settle(380)
                    page.set_viewport_size({'width': 1440, 'height': 900})
                    settle(420)

                    # ---------- 3. breakpoint + mobile drawer ----------
                    page.set_viewport_size({'width': 761, 'height': 900})
                    settle(420)
                    b761 = js("""() => ({menuVisible: !!document.querySelector('#menu-button')?.offsetParent,
                      sidebarInert: document.querySelector('#sidebar').hasAttribute('inert'),
                      toggleVisible: !!document.querySelector('#sidebar-toggle')?.offsetParent})""")
                    check(not b761['menuVisible'] and not b761['sidebarInert'] and b761['toggleVisible'], '761px 宽度仍为桌面侧栏（无抽屉按钮，侧栏非 inert）')
                    page.set_viewport_size({'width': 760, 'height': 900})
                    settle(420)
                    b760 = js("""() => ({menuVisible: !!document.querySelector('#menu-button')?.offsetParent,
                      sidebarInert: document.querySelector('#sidebar').hasAttribute('inert'),
                      scrimHidden: document.querySelector('#sidebar-scrim').hidden})""")
                    check(b760['menuVisible'] and b760['sidebarInert'] and b760['scrimHidden'], '760px 进入移动抽屉：菜单按钮可见、关闭的侧栏 inert、遮罩隐藏')

                    for width, height in [(390, 844), (320, 568)]:
                        page.set_viewport_size({'width': width, 'height': height})
                        settle(450)
                        js("() => window.scrollTo(0, 0)")
                        doc_over = overflow()
                        check(doc_over['doc'] <= 1, f'{width}×{height} 首页无横向溢出')
                        shot(f'dashboard-mobile-{width}.png')
                        page.click('#menu-button')
                        page.wait_for_selector('#sidebar.open')
                        settle(380)
                        drawer = js("""() => {
                          const sidebar=document.querySelector('#sidebar'), scrim=document.querySelector('#sidebar-scrim'), topbar=document.querySelector('.topbar');
                          const s=getComputedStyle(sidebar), sc=getComputedStyle(scrim), t=getComputedStyle(topbar);
                          const cmd=document.querySelector('#jinke-cmdk');
                          const brand=sidebar.querySelector('.brand-mark'), br=brand?brand.getBoundingClientRect():null, tr=topbar.getBoundingClientRect();
                          const probe=br?document.elementFromPoint(br.left+br.width/2, br.top+Math.max(2,Math.min(8,br.height/2))):null;
                          return {scrimVisible: !scrim.hidden,
                            expanded: document.querySelector('#menu-button').getAttribute('aria-expanded'),
                            inert: sidebar.hasAttribute('inert'),
                            bodyOverflow: document.documentElement.scrollWidth-window.innerWidth,
                            sidebarZ:Number(s.zIndex), scrimZ:Number(sc.zIndex), topbarZ:Number(t.zIndex), cmdkZ:cmd?(Number(getComputedStyle(cmd).zIndex)||200):200,
                            brandTop:br?br.top:null, brandH:br?br.height:null, topbarBottom:tr.bottom,
                            brandInSidebar:!!(probe&&probe.closest('#sidebar')), brandInTopbar:!!(probe&&probe.closest('.topbar')),
                            probeTag:probe?probe.tagName.toLowerCase():'none'};
                        }""")
                        check(drawer['scrimVisible'] and drawer['expanded'] == 'true' and not drawer['inert'], f'{width}px 抽屉打开：遮罩可见、aria-expanded=true、链接可聚焦')
                        report.setdefault('drawer_geometry', {})[str(width)] = {k: drawer[k] for k in ('sidebarZ', 'scrimZ', 'topbarZ', 'cmdkZ', 'brandTop', 'brandH', 'topbarBottom', 'brandInSidebar', 'brandInTopbar', 'probeTag')}
                        check(drawer['sidebarZ'] == 42 and drawer['scrimZ'] == 41 and drawer['topbarZ'] == 30 and drawer['sidebarZ'] > drawer['topbarZ'] and drawer['scrimZ'] > drawer['topbarZ'] and drawer['sidebarZ'] > drawer['scrimZ'] and drawer['sidebarZ'] < drawer['cmdkZ'], f'{width}px 抽屉层叠：遮罩 z-index 41 / 侧栏 42 均高于顶栏 30，且低于命令面板 {drawer["cmdkZ"]}')
                        check(drawer['brandTop'] is not None and drawer['brandTop'] >= 0 and drawer['brandInSidebar'] and not drawer['brandInTopbar'], f'{width}px 抽屉顶部智商博学品牌标识位于 .topbar 之上，顶部未被遮挡（brandTop={drawer["brandTop"]:.1f}，命中 {drawer["probeTag"]} ∈ #sidebar）')
                        shot(f'sidebar-open-{width}.png')
                        if width == 390:
                            js("() => { const a=document.activeElement; if(a&&a.blur)a.blur(); }")
                            reached = False
                            for _ in range(14):
                                page.keyboard.press('Tab')
                                if js("() => !!document.activeElement && !!document.activeElement.closest('#sidebar')"):
                                    reached = True
                                    break
                            check(reached, '390px 抽屉打开时 Tab 能进入侧栏链接')
                            page.keyboard.press('Escape')
                            settle(260)
                            closed = js("""() => ({open: document.querySelector('#sidebar').classList.contains('open'),
                              focusId: document.activeElement?.id||'', inert: document.querySelector('#sidebar').hasAttribute('inert')})""")
                            check(not closed['open'] and closed['focusId'] == 'menu-button' and closed['inert'], 'Escape 关闭抽屉并把焦点还给 #menu-button')
                            page.click('#menu-button')
                            page.wait_for_selector('#sidebar.open')
                            settle(300)
                            page.click('#sidebar .nav-item[aria-current="page"]')
                            settle(300)
                            check(not js("() => document.querySelector('#sidebar').classList.contains('open')"), '点击当前路由链接也会关闭移动抽屉')
                            page.click('#menu-button')
                            page.wait_for_selector('#sidebar.open')
                            settle(300)
                            page.click('#sidebar a[href="#lessons"]')
                            page.wait_for_selector('.published-grid')
                            settle(350)
                            check('#lessons' in page.url and not js("() => document.querySelector('#sidebar').classList.contains('open')"), '抽屉内点击其它路由会关闭抽屉并跳转')
                        else:
                            page.keyboard.press('Escape')
                            settle(250)
                            check(not js("() => document.querySelector('#sidebar').classList.contains('open')"), f'{width}px 短屏抽屉可正常关闭')
                    js("() => window.scrollTo(0, 0)")
                    shot('lessons-published-mobile-320.png')
                    check(overflow()['doc'] <= 1, '320×568 教学网页库无横向溢出')

                    page.set_viewport_size({'width': 1440, 'height': 900})
                    settle(420)
                    page.goto(origin + '/teacher/#dashboard', wait_until='domcontentloaded')
                    page.wait_for_selector('.tg-home')
                    settle(500)
                    shot('dashboard-1440-after-reload.png')
                    check(overflow()['doc'] <= 1, '1440×900 重载后首页无横向溢出')

                    # ---------- 4. SPA transitions (no full reload) ----------
                    js("""() => {
                      window.__tgTrail=[]; window.__tgMarker='alive';
                      const c=document.querySelector('#page-content');
                      const o=new MutationObserver(()=>{ const cls=c.className; const prev=window.__tgTrail[window.__tgTrail.length-1]; if(prev!==cls) window.__tgTrail.push(cls); });
                      o.observe(c,{attributes:true,attributeFilter:['class']});
                      window.__tgObs=o;
                    }""")
                    page.click('#sidebar a[href="#analytics"]')
                    page.wait_for_selector('#analytics-evidence-tabs')
                    wait_for_js("window.__tgTrail.some(c=>c.includes('tg-page-enter-forward'))", timeout=8000)
                    wait_for_js("document.querySelectorAll('#student-rows tr').length > 0", timeout=8000)
                    trail_f = js("() => window.__tgTrail.slice()")
                    check(any('tg-page-leave-forward' in c for c in trail_f) and any('tg-page-enter-forward' in c for c in trail_f), '前进到学情页：出现 forwards 方向感知的缓出 + 入场转场类')
                    check(js("() => window.__tgMarker === 'alive'"), '切页未整页重载（window 标记仍在）')
                    js("() => { window.__tgTrail=[]; }")
                    page.click('#sidebar a[href="#lessons"]')
                    page.wait_for_selector('.published-grid')
                    wait_for_js("window.__tgTrail.some(c=>c.includes('tg-page-enter-fade'))", timeout=8000)
                    trail_m = js("() => window.__tgTrail.slice()")
                    check(any('tg-page-enter-fade' in c for c in trail_m) and any('tg-page-leave-fade' in c for c in trail_m), '同级切页：出现淡出淡入转场类')
                    check(js("() => window.__tgMarker === 'alive'"), '同级切页未整页重载')
                    js("() => { window.__tgTrail=[]; }")
                    page.click('#sidebar a[href="#dashboard"]')
                    page.wait_for_selector('.tg-home')
                    wait_for_js("window.__tgTrail.some(c=>c.includes('tg-page-enter-back'))", timeout=8000)
                    trail_b = js("() => window.__tgTrail.slice()")
                    check(any('tg-page-enter-back' in c for c in trail_b) and any('tg-page-leave-back' in c for c in trail_b), '返回首页：back 方向转场类')
                    check(js("() => window.__tgMarker === 'alive'"), '返回首页未整页重载')

                    # ---------- 5. lesson library expanding tabs, local refresh ----------
                    page.click('#sidebar a[href="#lessons"]')
                    page.wait_for_selector('.published-grid')
                    settle(420)
                    tab_info = js("""() => {
                      const tabs=[...document.querySelectorAll('#lesson-tabs .tg-exp-tab')];
                      return {count:tabs.length, ids:tabs.map(t=>t.dataset.lessonFilter), tones:tabs.map(t=>t.dataset.tone),
                        labels:tabs.map(t=>t.textContent.replace(/\\s+/g,' ').trim()),
                        active:tabs.filter(t=>t.classList.contains('active')).map(t=>t.dataset.lessonFilter),
                        bodyId:!!document.querySelector('#lesson-library-body')};
                    }""")
                    check(tab_info['count'] == 6 and sorted(tab_info['ids']) == sorted(['published', 'all', 'draft', 'progress', 'done', 'deleted']), '教学网页库 6 档 Expanding Tab 全部渲染')
                    check(tab_info['active'] == ['published'] and tab_info['bodyId'], '网页库初始落在「已发布网页」局部容器')
                    js("() => { window.__lessonTabs=document.querySelector('#lesson-tabs'); window.__lessonBody=document.querySelector('#lesson-library-body'); }")
                    shot('lessons-published-1440.png')

                    def lesson_tab(filter_name, wait_js, expect_rows=None, shot_name=None):
                        page.click(f'#lesson-tabs [data-lesson-filter="{filter_name}"]')
                        wait_for_js(wait_js, timeout=8000)
                        settle(420)
                        same = js("""() => ({tabs: window.__lessonTabs===document.querySelector('#lesson-tabs'),
                          body: window.__lessonBody===document.querySelector('#lesson-library-body'),
                          active: [...document.querySelectorAll('#lesson-tabs .tg-exp-tab.active')].map(t=>t.dataset.lessonFilter)})""")
                        check(same['tabs'] and same['body'], f'网页库 {filter_name} 档切换仅局部刷新（#lesson-tabs 与 #lesson-library-body 节点未替换）')
                        check(same['active'] == [filter_name], f'网页库 {filter_name} 档 active 唯一且正确')
                        if expect_rows is not None:
                            rows = js("() => document.querySelectorAll('#lesson-library-body table tbody tr').length")
                            check(rows == expect_rows, f'网页库 {filter_name} 档行数 = {expect_rows}（实际 {rows}）')
                        if shot_name:
                            shot(shot_name)

                    lesson_tab('all', "document.querySelector('#lesson-library-body table tbody tr') !== null", 5, 'lessons-all-1440.png')
                    lesson_tab('draft', "document.querySelector('#lesson-library-body table tbody tr') !== null", 2)
                    lesson_tab('progress', "document.querySelector('#lesson-library-body table tbody tr') !== null", 1)
                    lesson_tab('done', "document.querySelector('#lesson-library-body table tbody tr') !== null", 2)
                    lesson_tab('deleted', "document.querySelector('#lesson-library-body [data-lesson-restore]') !== null", 1, 'lessons-deleted-1440.png')
                    check(js("() => document.querySelector('#lesson-library-body').textContent.includes('旧版计量经济学讲义')"), '删除历史档展示可恢复的旧讲义')
                    lesson_tab('published', "document.querySelectorAll('#lesson-library-body .published-grid article.published-page').length === 3")
                    label_state = js("""() => {
                      const tabs=[...document.querySelectorAll('#lesson-tabs .tg-exp-tab')];
                      const active=tabs.find(t=>t.classList.contains('active'));
                      const idle=tabs.find(t=>!t.classList.contains('active'));
                      const lab=e=>{const l=e.querySelector('.tg-exp-label'); const cs=l?getComputedStyle(l):null; return {opacity:cs?.opacity||'', cols:cs?.gridTemplateColumns||''};};
                      return {active:lab(active), idle:lab(idle)};
                    }""")
                    check(label_state['active']['opacity'] == '1' and label_state['active']['cols'] not in ('', '0px') and label_state['idle']['opacity'] == '0', '选中标签展开显示文字（opacity 1 / 非 0fr），未选中只显示图标')

                    # ---------- 5b. standalone 智慧讲解agent page ----------
                    page.click('#sidebar a[href="#studio"]')
                    page.wait_for_selector('.tg-studio #narration-source')
                    settle(450)
                    studio_diag = js("""() => {
                      const activeNav=[...document.querySelectorAll('#sidebar .nav-item.active')].map(i=>i.getAttribute('href'));
                      const teachOrder=[...document.querySelectorAll('#teaching-nav .nav-item')].map(i=>({href:i.getAttribute('href'),text:i.querySelector('.nav-text')?.textContent?.trim()||''}));
                      const opts=[...document.querySelectorAll('#narration-source option')].map(o=>({value:o.value,text:o.textContent.trim()}));
                      return {activeNav, teachOrder, opts, h1:document.querySelector('.tg-studio h1')?.textContent?.trim()||'',
                        breadcrumb:document.querySelector('#breadcrumb-page')?.textContent?.trim()||'',
                        sections:document.querySelectorAll('.nar-section-list .nar-section').length,
                        pubText:document.querySelector('.tg-studio-course-bar')?.innerText||'',
                        overflow:document.documentElement.scrollWidth-window.innerWidth};
                    }""")
                    report['studio_diag'] = studio_diag
                    check(studio_diag['teachOrder'] == [{'href': '#dashboard', 'text': '教学工作台'}, {'href': '#upload', 'text': '制作教学网页'}, {'href': '#studio', 'text': '智慧讲解agent'}], '教学空间侧栏顺序为：教学工作台 → 制作教学网页 → 智慧讲解agent')
                    check(studio_diag['activeNav'] == ['#studio'] and studio_diag['h1'] == '智慧讲解agent' and studio_diag['breadcrumb'] == '智慧讲解agent', '独立进入「智慧讲解agent」时高亮独立导航项并展示统一标题与面包屑')
                    check(len(studio_diag['opts']) >= 3 and studio_diag['sections'] == 3 and '未发布草稿' in studio_diag['pubText'] and studio_diag['overflow'] <= 1, '「智慧讲解agent」列出已完成/已发布教学网页与小节，无横向溢出')
                    page.select_option('#narration-source', 's-ready1')
                    wait_for_js("document.querySelector('.tg-studio-course-bar')?.innerText.includes('已发布')", timeout=8000)
                    settle(350)
                    pub_switched = js("() => ({text: document.querySelector('.tg-studio-course-bar')?.innerText || '', overflow: document.documentElement.scrollWidth - window.innerWidth})")
                    check('已发布' in pub_switched['text'] and '更新版本' in pub_switched['text'] and pub_switched['overflow'] <= 1, '「智慧讲解agent」切换至已发布教学网页后展示已发布状态与更新版本入口，无横向溢出')
                    shot('studio-narration-1440.png')
                    page.click('#studio-mode-video')
                    page.wait_for_selector('#studio-pane-video:not([hidden]) #video-brief')
                    settle(350)
                    check(overflow()['doc'] <= 1, '「智慧讲解agent」自主教学视频标签无横向溢出')
                    shot('studio-video-1440.png')
                    page.click('#studio-mode-narration')
                    page.wait_for_selector('#studio-pane-narration:not([hidden]) #narration-source')
                    settle(250)

                    # ---------- 6. work review tabs local refresh ----------
                    page.click('#sidebar a[href="#works"]')
                    page.wait_for_selector('.wr-shell')
                    page.wait_for_selector('#wr-panel .wr-form')
                    settle(350)
                    wtabs = js("""() => ({count:document.querySelectorAll('.wr-status-tabs .tg-exp-tab[data-status]').length,
                      active:[...document.querySelectorAll('.wr-status-tabs .tg-exp-tab.active')].map(t=>t.dataset.status),
                      tones:[...document.querySelectorAll('.wr-status-tabs .tg-exp-tab')].map(t=>t.dataset.tone)})""")
                    check(wtabs['count'] == 4 and wtabs['active'] == ['pending'], '作品审核 4 个 Expanding Tab（待审核/已展出/已退回修改/已撤下）')
                    shot('works-1440.png')
                    js("() => { window.__wrRef=document.querySelector('#wr-panel'); window.__wrTabsRef=document.querySelector('.wr-toolbar'); }")
                    page.click('.wr-status-tabs [data-status="approved"]')
                    wait_for_js("document.querySelector('#wr-panel .wr-item') !== null", timeout=8000)
                    settle(300)
                    check(js("() => window.__wrRef===document.querySelector('#wr-panel') && window.__wrTabsRef===document.querySelector('.wr-toolbar')"), '作品审核切换标签：#wr-panel 与工具栏节点均未替换（局部刷新）')
                    check(js("() => [...document.querySelectorAll('.wr-status-tabs .tg-exp-tab.active')].map(t=>t.dataset.status).join(',') === 'approved'"), '作品审核 approved 标签 active 正确')
                    page.click('#wr-panel .wr-item')
                    page.wait_for_selector('#wr-panel .wr-decided.ok')
                    settle(300)
                    check(js("() => window.__wrRef===document.querySelector('#wr-panel')"), '在作品列表选中作品只重绘 #wr-panel 内容')
                    shot('works-approved-1440.png')
                    page.click('.wr-status-tabs [data-status="pending"]')
                    wait_for_js("document.querySelector('#wr-panel .wr-form') !== null", timeout=8000)
                    settle(250)

                    # ---------- 7. analytics tabs local refresh ----------
                    page.click('#sidebar a[href="#analytics"]')
                    page.wait_for_selector('#analytics-evidence-tabs')
                    wait_for_js("document.querySelectorAll('#student-rows tr').length > 0", timeout=8000)
                    settle(500)
                    atabs = js("""() => {
                      const tabs=[...document.querySelectorAll('#analytics-evidence-tabs .tg-exp-tab')];
                      return {count:tabs.length, ids:tabs.map(t=>t.id), active:tabs.filter(t=>t.classList.contains('active')).map(t=>t.id),
                        readingHidden:document.querySelector('#analytics-reading-pane').hidden,
                        assessmentHidden:document.querySelector('#analytics-assessment-pane').hidden};
                    }""")
                    check(atabs['count'] == 3 and atabs['active'] == ['analytics-tab-reading'] and not atabs['readingHidden'] and atabs['assessmentHidden'], '学情三维度 Expanding Tab 齐全且初始展示阅读行为')
                    shot('analytics-reading-1440.png')
                    axis_bounds('#analytics-trend-stage', '桌面端 1440 阅读趋势图坐标轴边界')
                    js("() => { window.__anTabs=document.querySelector('#analytics-evidence-tabs'); window.__anHead=document.querySelector('#page-content .page-head'); }")
                    rect_reading = js("""() => {
                      const tabs=document.querySelector('#analytics-evidence-tabs').getBoundingClientRect();
                      const stage=document.querySelector('#page-content').getBoundingClientRect();
                      return {gutter:getComputedStyle(document.documentElement).scrollbarGutter, overflowY:getComputedStyle(document.documentElement).overflowY,
                        tabsL:tabs.left, tabsT:tabs.top, stageL:stage.left, stageW:stage.width};
                    }""")
                    page.click('#analytics-tab-assessment')
                    page.wait_for_selector('#analytics-course-curve')
                    page.wait_for_selector('#analytics-course-stage svg.tg-chart-svg')
                    settle(450)
                    check(js("() => window.__anTabs===document.querySelector('#analytics-evidence-tabs') && window.__anHead===document.querySelector('#page-content .page-head')"), '切到自测结果：标签组与页头节点未替换（无整页重绘）')
                    check(js("() => document.querySelector('#analytics-reading-pane').hidden && !document.querySelector('#analytics-assessment-pane').hidden"), '学情标签切换只显示目标 pane')
                    rect_assess = js("() => { const t=document.querySelector('#analytics-evidence-tabs').getBoundingClientRect(), s=document.querySelector('#page-content').getBoundingClientRect(); return {tabsL:t.left, tabsT:t.top, stageL:s.left, stageW:s.width}; }")
                    page.click('#analytics-tab-experiment')
                    wait_for_js("!document.querySelector('#analytics-experiment-pane').hidden")
                    settle(320)
                    rect_exp = js("() => { const t=document.querySelector('#analytics-evidence-tabs').getBoundingClientRect(), s=document.querySelector('#page-content').getBoundingClientRect(); return {tabsL:t.left, tabsT:t.top, stageL:s.left, stageW:s.width}; }")
                    report['analytics_tab_shift_diag'] = {'reading': rect_reading, 'assessment': rect_assess, 'experiment': rect_exp}
                    check(rect_reading['gutter'] == 'stable' and rect_reading['overflowY'] == 'scroll', '教师端根节点启用 scrollbar-gutter: stable 与 overflow-y: scroll 防止短页切长页水平跳动')
                    check(abs(rect_reading['stageL'] - rect_exp['stageL']) <= 0.5 and abs(rect_reading['stageW'] - rect_exp['stageW']) <= 0.5 and abs(rect_assess['tabsL'] - rect_exp['tabsL']) <= 0.5 and abs(rect_assess['tabsT'] - rect_exp['tabsT']) <= 0.5, '学情页在阅读行为 / 自测结果 / 实验结果之间切换时页面舞台与标签位置 0 偏移')
                    shot('analytics-experiment-1440.png')
                    page.click('#analytics-tab-assessment')
                    wait_for_js("!document.querySelector('#analytics-assessment-pane').hidden")
                    settle(350)
                    shot('analytics-assessment-1440.png')

                    # ---------- 8. chart geometry: 1:1 viewBox, circles, resize ----------
                    def geometry_measure(label):
                        js("() => { window.__curveCard=document.querySelector('#analytics-course-curve'); }")
                        page.wait_for_selector('#analytics-course-stage svg.tg-chart-svg')
                        settle(450)
                        geo = js("""() => {
                          const stage=document.querySelector('#analytics-course-stage'), svg=stage.querySelector('svg.tg-chart-svg');
                          const r=svg.getBoundingClientRect(), vb=svg.viewBox.baseVal;
                          const dots=[...svg.querySelectorAll('circle.tg-curve-dot')].map(c=>{const b=c.getBoundingClientRect();return [b.width,b.height];});
                          const texts=[...svg.querySelectorAll('text')].map(t=>{const b=t.getBoundingClientRect();return [b.width,b.height];});
                          return {vw:vb.width,vh:vb.height,rw:r.width,rh:r.height,par:svg.getAttribute('preserveAspectRatio'),
                            wat:svg.getAttribute('width'),hat:svg.getAttribute('height'),dots,
                            hits:svg.querySelectorAll('.tg-curve-hit').length, texts:texts,
                            cardSame: window.__curveCard===document.querySelector('#analytics-course-curve'),
                            stageW:stage.clientWidth, stageH:stage.clientHeight};
                        }""")
                        check(geo['par'] != 'none', f'{label}: SVG 未使用 preserveAspectRatio="none"')
                        check(abs(geo['rw'] - geo['vw']) <= 1.5 and abs(geo['rh'] - geo['vh']) <= 1.5, f'{label}: viewBox({geo["vw"]:.1f}×{geo["vh"]:.1f}) 与渲染像素({geo["rw"]:.1f}×{geo["rh"]:.1f}) 1:1')
                        check(geo['hits'] == 2 and len(geo['dots']) == 2, f'{label}: 2 门教学网页 → 2 个交互热区与 2 个主班数据点')
                        check(all(d[0] > 0 and 0.9 <= d[0] / d[1] <= 1.1 for d in geo['dots']), f'{label}: 数据点仍为正圆（宽高比 0.90–1.10）')
                        check(sum(1 for w, h in geo['texts'] if w > 0 and h > 0) >= 4, f'{label}: 坐标轴文字均具有可见像素尺寸')
                        check(geo['cardSame'], f'{label}: 重绘后 #analytics-course-curve 卡片节点保持不变')
                        return geo

                    geo_1920 = geometry_measure('1920×1080')
                    axis_bounds('#analytics-course-stage', '桌面端 1920 正确率曲线坐标轴边界')
                    shot('analytics-assessment-1920.png')
                    page.set_viewport_size({'width': 1280, 'height': 800})
                    settle(300)
                    js("() => window.scrollTo(0, 0)")
                    geo_1280 = geometry_measure('1280×800')
                    axis_bounds('#analytics-course-stage', '桌面端 1280 正确率曲线坐标轴边界')
                    page.set_viewport_size({'width': 1440, 'height': 900})
                    settle(350)
                    geo_1440 = geometry_measure('1440×900')
                    axis_bounds('#analytics-course-stage', '桌面端 1440 正确率曲线坐标轴边界')
                    course_anchors_desktop = js("""() => [...document.querySelectorAll('#analytics-course-stage svg text.tg-axis-text')].filter(t=>!t.textContent.trim().endsWith('%')).map(t=>({text:t.textContent, anchor:t.getAttribute('text-anchor'), x:Number(t.getAttribute('x'))}))""")
                    report['accuracy_axis_anchors_desktop'] = course_anchors_desktop
                    check(len(course_anchors_desktop) == 2 and course_anchors_desktop[0]['anchor'] == 'start' and course_anchors_desktop[-1]['anchor'] == 'end' and course_anchors_desktop[0]['x'] < course_anchors_desktop[-1]['x'] and all(len(label['text']) <= 14 for label in course_anchors_desktop), '桌面端正确率曲线 X 轴首标签 start 对齐左端、末标签 end 对齐右端，且标签长度 ≤14 字')
                    page.click('#sidebar-toggle')
                    page.wait_for_selector('.app-shell[data-sidebar="collapsed"]')
                    settle(550)
                    geo_collapsed = geometry_measure('1440×900 折叠侧栏')
                    check(geo_collapsed['stageW'] > geo_1440['stageW'] + 20, '折叠侧栏后图表舞台变宽（布局真实响应）')
                    page.click('#sidebar-toggle')
                    wait_for_js("document.querySelector('.app-shell').dataset.sidebar !== 'collapsed'")
                    settle(650)
                    geo_reexpand = geometry_measure('1440×900 重新展开')
                    check(abs(geo_reexpand['rw'] - geo_1440['rw']) <= 2, '重新展开侧栏后 ResizeObserver 将图表恢复到原宽度')
                    js("() => window.scrollTo(0, 0)")

                    # ---------- 9. three-state tooltip ----------
                    page.set_viewport_size({'width': 1440, 'height': 1000})
                    settle(350)
                    page.locator('#analytics-course-curve').scroll_into_view_if_needed()
                    settle(300)
                    hit0 = page.locator('#analytics-course-stage .tg-curve-hit').nth(0)
                    hit1 = page.locator('#analytics-course-stage .tg-curve-hit').nth(1)

                    def tip_state():
                        return js("""() => {
                          const tip=document.querySelector('#analytics-course-tip'); const r=tip.getBoundingClientRect();
                          const stage=document.querySelector('#analytics-course-stage').getBoundingClientRect();
                          const rows=[...tip.querySelectorAll('.tg-tip-row')].map(row=>({sw:row.scrollWidth,cw:row.clientWidth,
                             vals:[...row.querySelectorAll('.tg-tip-val')].map(v=>{const b=v.getBoundingClientRect();const cs=getComputedStyle(v);return {sw:v.scrollWidth,cw:v.clientWidth,ws:cs.whiteSpace,h:b.height};})}));
                          return {visible:tip.classList.contains('is-visible'), text:tip.innerText, html:tip.innerHTML,
                            backdrop:getComputedStyle(tip).backdropFilter,
                            rect:{l:r.left,t:r.top,r:r.right,b:r.bottom,w:r.width,h:r.height},
                            stage:{l:stage.left,t:stage.top,r:stage.right,b:stage.bottom},
                            viewport:{w:window.innerWidth,h:window.innerHeight},
                            rows, title:tip.querySelector('.tg-tip-title')?.textContent||'', sub:tip.querySelector('.tg-tip-sub')?.textContent||'',
                            lefts:[...tip.querySelectorAll('.tg-tip-left')].map(x=>x.textContent.trim())};
                        }""")

                    def assert_tip_clean(label):
                        t = tip_state()
                        check(t['visible'], f'{label}: 数据浮窗显示')
                        check('blur' in t['backdrop'], f'{label}: 浮窗在支持环境下启用 backdrop-filter 毛玻璃（显示 {t["backdrop"]}）')
                        check(t['rect']['l'] >= -1 and t['rect']['t'] >= -1 and t['rect']['r'] <= t['viewport']['w'] + 1 and t['rect']['b'] <= t['viewport']['h'] + 1, f'{label}: 浮窗完整位于视口内')
                        check(len(t['rows']) >= 1 and all(row['sw'] <= row['cw'] + 1 for row in t['rows']), f'{label}: 每个浮窗数据行单行不横向溢出')
                        check(all(v['sw'] <= v['cw'] + 1 and v['ws'] == 'nowrap' for row in t['rows'] for v in row['vals']), f'{label}: 数值列 white-space:nowrap 且无裁切')
                        return t

                    def tip_geometry(tip_id):
                        return js("""(tipId) => {
                          const tip=document.getElementById(tipId); if(!tip) return null;
                          const r=tip.getBoundingClientRect(); const stage=tip.parentElement.getBoundingClientRect();
                          const rows=[...tip.querySelectorAll('.tg-tip-row')].map(row=>({sw:row.scrollWidth, cw:row.clientWidth,
                            vals:[...row.querySelectorAll('.tg-tip-val')].map(v=>({sw:v.scrollWidth, cw:v.clientWidth, ws:getComputedStyle(v).whiteSpace}))}));
                          return {visible:tip.classList.contains('is-visible'), text:tip.innerText,
                            rect:{l:r.left,t:r.top,r:r.right,b:r.bottom,w:r.width,h:r.height},
                            stage:{l:stage.left,t:stage.top,r:stage.right,b:stage.bottom,w:stage.width,h:stage.height},
                            viewport:{w:window.innerWidth,h:window.innerHeight}, rows};
                        }""", tip_id)

                    hit0.hover()
                    page.wait_for_selector('#analytics-course-tip.is-visible')
                    settle(260)
                    t_hover = assert_tip_clean('悬停第一门课程')
                    check('面板数据与政策评估：从固定效应到双重差分' in t_hover['text'] and '92.5%' in t_hover['text'], '悬停浮窗显示第一门课程名与首次正确率 92.5%')
                    check('首次作答正确率' in t_hover['sub'], '悬停浮窗标注当前口径为首次作答正确率')
                    shot('analytics-accuracy-tip-hover-1440.png', full=False)
                    page.mouse.move(6, 6)
                    wait_for_js("!document.querySelector('#analytics-course-tip').classList.contains('is-visible')", timeout=4000)
                    check(True, '鼠标移出后浮窗隐藏')

                    hit1.focus()
                    settle(300)
                    wait_for_js("document.querySelector('#analytics-course-tip').classList.contains('is-visible')", timeout=4000)
                    settle(260)
                    t_focus = assert_tip_clean('聚焦第二门课程')
                    check('双重差分与合成控制' in t_focus['text'] and '75%' in t_focus['text'], '聚焦浮窗显示第二门课程「双重差分与合成控制」与首次正确率')
                    shot('analytics-accuracy-tip-focus-1440.png', full=False)

                    js("() => { window.__stageSvg=document.querySelector('#analytics-course-stage svg'); window.__curveCard=document.querySelector('#analytics-course-curve'); }")
                    hit0.click()
                    page.wait_for_selector('#analytics-course-tip.is-visible')
                    settle(280)
                    t_click = assert_tip_clean('点击第一门课程')
                    check('92.5%' in t_click['text'], '点击浮窗显示第一门课程首次正确率')
                    page.mouse.move(6, 6)
                    settle(320)
                    check(js("() => document.querySelector('#analytics-course-tip').classList.contains('is-visible')"), '点击后浮窗为固定态：鼠标移开仍显示')
                    check(js("() => window.__stageSvg===document.querySelector('#analytics-course-stage svg') && window.__curveCard===document.querySelector('#analytics-course-curve')"), '点击数据浮窗不重绘图表 SVG 与卡片')
                    shot('analytics-accuracy-tip-click-1440.png', full=False)
                    page.keyboard.press('Escape')
                    wait_for_js("!document.querySelector('#analytics-course-tip').classList.contains('is-visible')", timeout=4000)
                    check(True, 'Escape 取消固定并隐藏浮窗')

                    page.click('[data-accuracy-mode="latest"]')
                    settle(450)
                    check(js("() => window.__curveCard===document.querySelector('#analytics-course-curve') && window.__stageSvg!==document.querySelector('#analytics-course-stage svg')"), '切换「订正后最新正确率」只重绘图表舞台内的 SVG，卡片节点不变')
                    hit0.hover()
                    page.wait_for_selector('#analytics-course-tip.is-visible')
                    settle(260)
                    t_latest = assert_tip_clean('最新正确率口径')
                    check('97.5%' in t_latest['text'] and '订正后最新正确率' in t_latest['sub'], '最新口径浮窗显示 97.5% 与订正后口径说明')
                    page.click('[data-accuracy-mode="first"]')
                    settle(350)
                    js("() => { window.__curveCard=document.querySelector('#analytics-course-curve'); window.__stageSvg=document.querySelector('#analytics-course-stage svg'); }")
                    page.mouse.move(6, 6)
                    settle(200)

                    page.click('[data-compare-class="cls-b"]')
                    wait_for_js("document.querySelector('#analytics-course-stage svg circle.tg-curve-dot[data-series=\"cls-b\"]') !== null", timeout=8000)
                    settle(500)
                    check(any('/classrooms/cls-b/learning-analytics/assessments' in item[1] for item in requests_log), '选择对比班后发出该班学情自测读取请求')
                    check(js("() => window.__curveCard===document.querySelector('#analytics-course-curve')"), '加入对比班后正确率卡片节点未替换')
                    cmp_info = js("""() => ({dots: document.querySelectorAll('#analytics-course-stage svg circle.tg-curve-dot[data-series="cls-b"]').length,
                      legend: document.querySelector('#analytics-course-legend').innerText,
                      pressed: document.querySelector('[data-compare-class="cls-b"]').getAttribute('aria-pressed')})""")
                    check(cmp_info['dots'] == 2 and '二班' in cmp_info['legend'] and cmp_info['pressed'] == 'true', '对比班曲线与图例出现（2 个数据点），对比胶囊 aria-pressed=true')
                    hit0.hover()
                    page.wait_for_selector('#analytics-course-tip.is-visible')
                    settle(300)
                    t_cmp = assert_tip_clean('对比班浮窗')
                    check(len(t_cmp['rows']) == 2 and '二班' in t_cmp['text'] and ('81.25%' in t_cmp['text'] or '81.3%' in t_cmp['text']), '对比班浮窗同时显示两个班正确率（含二班 81.25%）')
                    shot('analytics-accuracy-compare-1440.png', full=False)
                    geo_cmp = js("""() => { const svg=document.querySelector('#analytics-course-stage svg'); const r=svg.getBoundingClientRect(); const vb=svg.viewBox.baseVal;
                      const dots=[...svg.querySelectorAll('circle.tg-curve-dot')].map(c=>{const b=c.getBoundingClientRect();return b.width/b.height;});
                      return {ok: Math.abs(r.width-vb.width)<=1.5 && Math.abs(r.height-vb.height)<=1.5, dots, count:dots.length}; }""")
                    check(geo_cmp['ok'] and geo_cmp['count'] == 4 and all(0.9 <= q <= 1.1 for q in geo_cmp['dots']), '两条曲线共 4 个数据点仍保持正圆且 viewBox 1:1')
                    page.mouse.move(6, 6)
                    page.keyboard.press('Escape')
                    settle(250)
                    page.click('[data-compare-class="cls-b"]')
                    settle(400)
                    check(js("() => document.querySelector('#analytics-course-stage svg circle.tg-curve-dot[data-series=\"cls-b\"]') === null"), '再次点击对比班胶囊可取消对比曲线')

                    # mobile chart sanity
                    page.set_viewport_size({'width': 390, 'height': 844})
                    settle(500)
                    js("() => window.scrollTo(0, 0)")
                    shot('analytics-assessment-mobile-390.png')
                    no_doc_overflow('390×844 学情自测结果（含正确率曲线）无横向溢出')
                    geo_mobile = js("""() => { const svg=document.querySelector('#analytics-course-stage svg'); const r=svg.getBoundingClientRect(); const vb=svg.viewBox.baseVal;
                      return {ok: Math.abs(r.width-vb.width)<=1.5 && Math.abs(r.height-vb.height)<=1.5, vw:vb.width, vh:vb.height, rw:r.width, rh:r.height}; }""")
                    check(geo_mobile['ok'], '390×844 移动端曲线 viewBox 仍与渲染像素 1:1')
                    axis_bounds('#analytics-course-stage', '390×844 移动端正确率曲线坐标轴边界')
                    course_anchors_mobile = js("""() => [...document.querySelectorAll('#analytics-course-stage svg text.tg-axis-text')].filter(t=>!t.textContent.trim().endsWith('%')).map(t=>({text:t.textContent, anchor:t.getAttribute('text-anchor'), x:Number(t.getAttribute('x'))}))""")
                    report['accuracy_axis_anchors_mobile'] = course_anchors_mobile
                    check(len(course_anchors_mobile) == 2 and course_anchors_mobile[0]['anchor'] == 'start' and course_anchors_mobile[-1]['anchor'] == 'end' and all(len(label['text']) <= 8 for label in course_anchors_mobile), '390×844 移动端正确率曲线 X 轴首末标签分用 start/end 对齐，且长度 ≤8 字')
                    # mobile touch: tapping a data point pins the tooltip, which must stay inside its stage
                    page.locator('#analytics-course-stage .tg-curve-hit').first.click()
                    page.wait_for_selector('#analytics-course-tip.is-visible', timeout=5000)
                    settle(320)
                    tm_acc = tip_geometry('analytics-course-tip')
                    report.setdefault('tip_geometry_mobile', {})['accuracy'] = tm_acc
                    check(tm_acc is not None and tm_acc['visible'] and '92.5%' in tm_acc['text'], '390×844 轻点正确率数据点显示课程浮窗（92.5%）')
                    check(tm_acc['rect']['l'] >= tm_acc['stage']['l'] - 1 and tm_acc['rect']['r'] <= tm_acc['stage']['r'] + 1 and tm_acc['rect']['t'] >= tm_acc['stage']['t'] - 1 and tm_acc['rect']['b'] <= tm_acc['stage']['b'] + 1, '390×844 正确率浮窗完整位于图表舞台内')
                    check(tm_acc['rect']['l'] >= -1 and tm_acc['rect']['r'] <= tm_acc['viewport']['w'] + 1, '390×844 正确率浮窗完整位于视口宽度内')
                    check(len(tm_acc['rows']) >= 1 and all(row['sw'] <= row['cw'] + 1 for row in tm_acc['rows']) and all(v['sw'] <= v['cw'] + 1 and v['ws'] == 'nowrap' for row in tm_acc['rows'] for v in row['vals']), '390×844 正确率浮窗数据行与数值列不横向溢出')
                    no_doc_overflow('390×844 正确率浮窗显示时无横向溢出')
                    shot('analytics-accuracy-tip-mobile-390.png', full=False)
                    page.keyboard.press('Escape')
                    settle(300)
                    check(not js("() => document.querySelector('#analytics-course-tip').classList.contains('is-visible')"), '390×844 Escape 收起正确率浮窗')
                    no_doc_overflow('390×844 收起正确率浮窗后无横向溢出')
                    page.click('#analytics-tab-reading')
                    page.wait_for_selector('#analytics-reading-pane:not([hidden])')
                    settle(500)
                    no_doc_overflow('390×844 切回学情阅读分布后无横向溢出')
                    shot('analytics-reading-mobile-390.png')
                    axis_bounds('#analytics-trend-stage', '390×844 移动端阅读趋势图坐标轴边界')
                    page.locator('#analytics-trend-stage .tg-curve-hit').first.click()
                    page.wait_for_selector('#analytics-trend-tip.is-visible', timeout=5000)
                    settle(320)
                    tm_tr = tip_geometry('analytics-trend-tip')
                    report.setdefault('tip_geometry_mobile', {})['trend'] = tm_tr
                    check(tm_tr is not None and tm_tr['visible'] and len(tm_tr['rows']) >= 1, '390×844 轻点阅读趋势数据点显示浮窗')
                    check(tm_tr['rect']['l'] >= tm_tr['stage']['l'] - 1 and tm_tr['rect']['r'] <= tm_tr['stage']['r'] + 1 and tm_tr['rect']['t'] >= tm_tr['stage']['t'] - 1 and tm_tr['rect']['b'] <= tm_tr['stage']['b'] + 1, '390×844 阅读趋势浮窗完整位于图表舞台内')
                    check(tm_tr['rect']['l'] >= -1 and tm_tr['rect']['r'] <= tm_tr['viewport']['w'] + 1, '390×844 阅读趋势浮窗完整位于视口宽度内')
                    check(all(row['sw'] <= row['cw'] + 1 for row in tm_tr['rows']), '390×844 阅读趋势浮窗数据行不横向溢出')
                    no_doc_overflow('390×844 阅读趋势浮窗显示时无横向溢出')
                    shot('analytics-reading-trend-tip-mobile-390.png', full=False)
                    page.keyboard.press('Escape')
                    settle(300)
                    check(not js("() => document.querySelector('#analytics-trend-tip').classList.contains('is-visible')"), '390×844 Escape 收起阅读趋势浮窗')
                    no_doc_overflow('390×844 收起阅读趋势浮窗后无横向溢出')
                    page.set_viewport_size({'width': 1440, 'height': 900})
                    settle(450)

                    # ---------- 10. palette on ordinary page (Ctrl+K) ----------
                    page.click('#sidebar a[href="#dashboard"]')
                    page.wait_for_selector('.tg-home')
                    settle(400)
                    page.keyboard.press('Control+K')
                    wait_for_js("!document.querySelector('#jinke-cmdk').hidden")
                    settle(250)
                    check(js("() => document.activeElement && document.activeElement.id === 'cmdk-input'"), 'Ctrl+K 在普通页面打开全局命令面板并聚焦搜索框')
                    shot('palette-1440.png')
                    page.keyboard.press('Escape')
                    wait_for_js("document.querySelector('#jinke-cmdk').hidden")
                    check(True, 'Escape 关闭命令面板')
                    page.click('#cmdk-trigger')
                    wait_for_js("!document.querySelector('#jinke-cmdk').hidden")
                    settle(250)
                    check(True, '点击顶栏 #cmdk-trigger 可重复打开同一命令面板单例')
                    page.keyboard.press('Escape')
                    wait_for_js("document.querySelector('#jinke-cmdk').hidden")

                    # ---------- 11. preview isolation (lesson-preview + word iframe) ----------
                    page.click('#sidebar a[href="#lessons"]')
                    page.wait_for_selector('.published-grid')
                    settle(400)
                    page.click('[data-published-preview="course-panel"]')
                    page.wait_for_selector('#dialog[open] .lesson-preview[data-lesson-preview]')
                    settle(500)
                    shot('preview-lesson-1440.png')
                    page.keyboard.press('Control+K')
                    settle(300)
                    check(js("() => document.querySelector('#jinke-cmdk').hidden"), 'dialog[open] 时 Ctrl+K 不打开命令面板')
                    glass_hits = js("""() => {
                      const dialog=document.querySelector('#dialog');
                      const hits=[];
                      const walk=(rules)=>{ for(const rule of rules){
                        if(rule.cssRules){ walk(rule.cssRules); continue; }
                        const sel=rule.selectorText; if(!sel) continue;
                        for(const part of sel.split(',')){
                          const s=part.trim(); if(!s || s.startsWith(':root') || s.startsWith('@')) continue;
                          if(s.includes('#dialog')) continue;
                          if(!s.startsWith('body.teacher-glass')) continue;
                          if(s.includes('.teacher-glass .app-shell #page-content') || s.includes('.teacher-glass .app-shell .topbar') || s.includes('.teacher-glass .app-shell .sidebar')) { hits.push(s); continue; }
                        }
                      } };
                      for(const sheet of document.styleSheets){ if(!(sheet.href||'').includes('teacher-glass.css')) continue;
                        try{ walk(sheet.cssRules); }catch(error){ hits.push('unreadable:'+error.message); } }
                      return {hits: hits.slice(0,20), total: hits.length};
                    }""")
                    # The previous walk intentionally skips dialog-excluded rules; hits means a rule that could style the dialog with page-scoped selectors.
                    preview_style = js("""() => { const p=document.querySelector('#dialog .lesson-preview'); const cs=getComputedStyle(p);
                      return {backdrop:cs.backdropFilter||cs.webkitBackdropFilter||'none', borderRadius:cs.borderRadius, bg:cs.backgroundColor}; }""")
                    check(glass_hits['total'] == 0, '白名单隔离：无 page-content 作用域教师玻璃规则命中 #dialog 内 .lesson-preview（0 命中）')
                    check(preview_style['backdrop'] == 'none', '.lesson-preview 未被注入玻璃 backdrop-filter')
                    page.click('#dialog-close')
                    wait_for_js("!document.querySelector('#dialog').open")
                    settle(300)
                    check(js("() => document.querySelectorAll('.published-grid article.published-page').length === 3"), '关闭普通预览后教学网页库完整恢复、无残留污染')
                    page.click('[data-published-preview="course-dp"]')
                    page.wait_for_selector('#dialog[open] .word-course-preview iframe[data-word-course-frame]')
                    frame = page.frame_locator('#dialog .word-course-preview iframe[data-word-course-frame]')
                    frame.locator('#word-course-marker').wait_for(timeout=8000)
                    settle(400)
                    check(frame.locator('#word-course-marker').inner_text() == '词课', 'Word 课程预览 iframe 内真实渲染（#word-course-marker）')
                    word_hits = js("""() => {
                      const wrap=document.querySelector('#dialog .word-course-preview');
                      const hits=[];
                      for(const sheet of document.styleSheets){ if(!(sheet.href||'').includes('teacher-glass.css')) continue;
                        let rules=[]; try{ rules=[...sheet.cssRules]; }catch(error){ hits.push('unreadable'); continue; }
                        const stack=[...rules];
                        while(stack.length){ const rule=stack.pop(); if(rule.cssRules){ stack.push(...rule.cssRules); continue; }
                          const sel=rule.selectorText; if(!sel) continue; for(const part of sel.split(',')){
                            const s=part.trim(); if(!s || s.includes('#dialog') || !s.startsWith('body.teacher-glass')) continue;
                            try{ if(document.querySelector(s) && (wrap.matches(s) || (document.querySelector('#dialog')||wrap).querySelector(s.replace(/^.*?\\s/, '')))) hits.push(s); }catch(error){}
                          }
                        }
                      }
                      const iframe=document.querySelector('#dialog .word-course-preview iframe');
                      return {hits:hits.slice(0,10), total:hits.length, backdrop:getComputedStyle(wrap).backdropFilter||'none', iframeBackdrop:getComputedStyle(iframe).backdropFilter||'none'};
                    }""")
                    check(word_hits['total'] == 0, '白名单隔离：Word 课程预览外层与 iframe 均无教师玻璃规则命中')
                    check(word_hits['backdrop'] == 'none' and word_hits['iframeBackdrop'] == 'none', 'Word 预览容器与 iframe 未被注入玻璃模糊')
                    shot('preview-word-1440.png')
                    page.keyboard.press('Escape')
                    wait_for_js("!document.querySelector('#dialog').open")
                    settle(300)
                    check(js("() => document.querySelectorAll('.published-grid article.published-page').length === 3 && !document.querySelector('#dialog').open"), '关闭 Word 预览后页面恢复、无残留 dialog')

                    # ---------- 12. dirty editor palette guard and beforeunload ----------
                    page.goto(origin + '/teacher/#editor', wait_until='domcontentloaded')
                    page.wait_for_selector('#page-content .page-head')
                    settle(500)
                    page.evaluate("() => { const c=document.querySelector('#page-content'); c.insertAdjacentHTML('beforeend','<input id=\"__tg_dirty\" type=\"text\">'); document.querySelector('#__tg_dirty').dispatchEvent(new Event('input',{bubbles:true})); }")
                    page.keyboard.press('Control+K')
                    wait_for_js("!document.querySelector('#jinke-cmdk').hidden")
                    settle(220)
                    check(js("() => document.activeElement && document.activeElement.id === 'cmdk-input'"), '编辑页 dirty 状态下 Ctrl+K 仍可打开命令面板')
                    page.keyboard.press('Escape')
                    wait_for_js("document.querySelector('#jinke-cmdk').hidden")
                    dialogs = []

                    def on_beforeunload(dialog):
                        dialogs.append(dialog.type)
                        dialog.dismiss()

                    page.on('dialog', on_beforeunload)
                    try:
                        page.reload(wait_until='domcontentloaded', timeout=6000)
                    except PlaywrightError:
                        pass
                    settle(600)
                    page.remove_listener('dialog', on_beforeunload)
                    check('beforeunload' in dialogs, 'dirty 编辑页刷新触发浏览器 beforeunload 确认（原生拦截）')
                    check('#editor' in page.url, '取消 beforeunload 后仍停留在编辑页')
                    page.once('dialog', lambda dialog: dialog.accept())
                    try:
                        page.reload(wait_until='domcontentloaded', timeout=10000)
                    except PlaywrightError:
                        pass
                    page.wait_for_selector('#page-content .page-head')
                    settle(500)
                    page.keyboard.press('Control+K')
                    wait_for_js("!document.querySelector('#jinke-cmdk').hidden")
                    check(True, '确认刷新后 dirty 守卫清除、命令面板可正常打开')
                    page.keyboard.press('Escape')
                    wait_for_js("document.querySelector('#jinke-cmdk').hidden")

                    # ---------- 13. classroom delete button & account profile button ----------
                    page.set_viewport_size({'width': 1440, 'height': 900})
                    page.click('#profile-button')
                    page.wait_for_selector('.account-grid')
                    settle(350)
                    check(js("() => document.querySelector('#profile-button').classList.contains('active') && document.querySelectorAll('#sidebar .nav-item.active').length === 0"), '点击底部账号胶囊进入账号设置，底部胶囊高亮且侧栏无重复选中')
                    page.click('#sidebar a[href="#classes"]')
                    page.wait_for_selector('.class-grid .class-card')
                    settle(350)
                    del_diag = js("""() => {
                      const card=document.querySelector('.class-card');
                      const codeBtn=card.querySelector('[data-code]');
                      const delBtn=card.querySelector('[data-delete-class]');
                      const cr=codeBtn.getBoundingClientRect(), dr=delBtn.getBoundingClientRect();
                      const cs=getComputedStyle(codeBtn), ds=getComputedStyle(delBtn);
                      return {
                        cards:document.querySelectorAll('.class-card').length,
                        afterCode:codeBtn.nextElementSibling===delBtn,
                        text:delBtn.textContent.trim(),
                        bg:ds.backgroundColor, color:ds.color,
                        codeH:Math.round(cr.height), delH:Math.round(dr.height),
                        codeR:cs.borderRadius, delR:ds.borderRadius,
                      };
                    }""")
                    report['delete_class_diag'] = del_diag
                    check(del_diag['cards'] == 4 and del_diag['afterCode'] and del_diag['text'] == '删除班级', '每个班级卡片在「重新生成班级码」后紧跟「删除班级」按钮')
                    check(del_diag['bg'] == 'rgb(196, 69, 59)' and del_diag['color'] == 'rgb(255, 255, 255)' and abs(del_diag['codeH'] - del_diag['delH']) <= 1 and del_diag['codeR'] == del_diag['delR'], '「删除班级」按钮为红底白字且与前排按钮高度、圆角形状一致')
                    shot('classes-1440.png')
                    page.click('.class-card [data-delete-class="cls-d"]')
                    page.wait_for_selector('#dialog[open] #delete-class-submit')
                    settle(220)
                    page.click('#delete-class-submit')
                    wait_for_js("document.querySelectorAll('.class-card').length === 3 && !document.querySelector('#dialog').open")
                    settle(300)
                    check(js("() => document.querySelectorAll('.class-card').length === 3"), '二次确认删除班级后调用 DELETE 接口并从列表即时移除')
                    state['deleted_class_ids'] = []

                    # ---------- 13b. extreme content / empty / failure states ----------
                    page.set_viewport_size({'width': 1440, 'height': 900})
                    state.update({'empty': False, 'only_published': False, 'big_badges': True, 'fail_classes': False})
                    page.goto(origin + '/teacher/#dashboard', wait_until='domcontentloaded')
                    page.reload(wait_until='domcontentloaded')
                    page.wait_for_selector('.tg-home')
                    settle(450)
                    badges = js("""() => {
                      const rows=[...document.querySelectorAll('.nav-count')].map(n=>{const r=n.getBoundingClientRect(); const item=n.closest('.nav-item').getBoundingClientRect();
                        return {text:n.textContent.trim(), w:r.width, sw:n.scrollWidth, cw:n.clientWidth, rightDelta:r.right-item.right}; });
                      return {rows, overflow:document.documentElement.scrollWidth-window.innerWidth};
                    }""")
                    big = [b for b in badges['rows'] if b['text'] == '128']
                    report['big_badge_diag'] = badges
                    check(len(big) >= 1 and big[0]['w'] >= 20 and big[0]['sw'] <= big[0]['cw'] + 1 and big[0]['rightDelta'] <= -2, '三位数角标 128 完整显示且不溢出导航胶囊')
                    check(badges['overflow'] <= 1, '多位数角标下首页无横向溢出')
                    shot('dashboard-big-badges-1440.png')

                    state.update({'empty': False, 'only_published': True, 'big_badges': False})
                    page.goto(origin + '/teacher/#dashboard', wait_until='domcontentloaded')
                    page.reload(wait_until='domcontentloaded')
                    page.wait_for_selector('.tg-home')
                    settle(450)
                    solo = js("""() => ({resume:document.querySelectorAll('.tg-resume-card').length, h1:document.querySelector('.tg-hero-card h1')?.textContent||'',
                      emptyBlocks:document.querySelectorAll('#page-content .empty-state, #page-content .tg-steps').length,
                      overflow:document.documentElement.scrollWidth-window.innerWidth})""")
                    report['only_published_diag'] = solo
                    check(solo['resume'] == 0 and solo['h1'] != '' and '今天从哪开始' in solo['h1'], '仅已发布课程时：无续做卡，主标题不误报“继续把课上完”')
                    check(solo['overflow'] <= 1, '仅已发布状态无横向溢出')
                    shot('dashboard-only-published-1440.png')

                    state.update({'empty': True, 'only_published': False})
                    page.goto(origin + '/teacher/#dashboard', wait_until='domcontentloaded')
                    page.reload(wait_until='domcontentloaded')
                    page.wait_for_selector('.tg-home')
                    settle(450)
                    empty_dash = js("""() => ({resume:document.querySelectorAll('.tg-resume-card').length, empties:document.querySelectorAll('#page-content .empty-state, #page-content .tg-steps').length,
                      h1:document.querySelector('.tg-hero-card h1')?.textContent||'', overflow:document.documentElement.scrollWidth-window.innerWidth,
                      buttons:[...document.querySelectorAll('#page-content a.btn')].filter(b=>b.offsetWidth>0).map(b=>({text:(b.textContent||'').replace(/\\s+/g,' ').trim(),primary:b.classList.contains('primary'),href:b.getAttribute('href')||''}))})""")
                    check(empty_dash['resume'] == 0 and empty_dash['empties'] >= 1, '纯空态首页：无续做卡，显示空状态/下一步引导')
                    check(empty_dash['overflow'] <= 1, '纯空态首页无横向溢出')
                    primary_buttons = [b for b in empty_dash['buttons'] if b['primary']]
                    import_buttons = [b for b in empty_dash['buttons'] if b['text'] == '导入教材']
                    report['empty_dashboard_buttons'] = empty_dash['buttons']
                    check(len(primary_buttons) == 1 and '制作教学网页' in primary_buttons[0]['text'] and len(import_buttons) == 1 and not import_buttons[0]['primary'] and import_buttons[0]['href'] == '#upload', '纯空态首页同屏只有 1 个实心 .btn.primary（Hero「制作教学网页」）；空态卡片「导入教材」为次按钮 .btn 并保留 #upload 跳转')
                    shot('dashboard-empty-1440.png')
                    page.click('#sidebar a[href="#lessons"]')
                    page.wait_for_selector('.empty-state')
                    settle(300)
                    shot('lessons-empty-1440.png')
                    page.click('#sidebar a[href="#works"]')
                    page.wait_for_selector('.wr-shell')
                    page.wait_for_selector('.wr-none')
                    settle(350)
                    check('没有待审核的作品' in page.locator('#wr-panel').inner_text(), '空态作品审核页展示「暂时没有待审核的作品」与空态详情')
                    shot('works-empty-1440.png')

                    state.update({'empty': False, 'only_published': False, 'big_badges': False, 'fail_classes': True})
                    page.goto(origin + '/teacher/#dashboard', wait_until='domcontentloaded')
                    page.reload(wait_until='domcontentloaded')
                    page.wait_for_selector('#reload-page', timeout=8000)
                    settle(350)
                    fail_state = js("""() => ({conn:document.querySelector('#connection-label')?.textContent||'', hasReload:!!document.querySelector('#reload-page'),
                      text:document.querySelector('#page-content')?.innerText||'', overflow:document.documentElement.scrollWidth-window.innerWidth})""")
                    check(fail_state['hasReload'] and '连接待恢复' in fail_state['conn'], '首页接口失败：显示「连接待恢复」与可重试错误页，不白屏')
                    check(fail_state['overflow'] <= 1 and not report['errors'], '接口失败态无横向溢出且无未捕获页面异常')
                    shot('dashboard-error-1440.png')
                    state['fail_classes'] = False
                    page.click('#reload-page')
                    page.wait_for_selector('.tg-home')
                    settle(400)
                    check(True, '点击「重新加载」后错误页可恢复为正常首页')

                    # ---------- 14. non-teacher entries do not load teacher-glass.css ----------
                    p2 = context.new_page()
                    try:
                        for path in ['/login?portal=teacher', '/admin', '/student/kecheng/demo', '/published-lesson']:
                            p2.goto(origin + path, wait_until='domcontentloaded', timeout=15000)
                            p2.wait_for_timeout(300)
                            has_glass = p2.evaluate("() => !!document.querySelector('link[href*=\"teacher-glass.css\"]') || [...document.styleSheets].some(s=>(s.href||'').includes('teacher-glass.css'))")
                            check(not has_glass, '非教师入口不加载 teacher-glass.css：' + path)
                    finally:
                        p2.close()

                    check(not unexpected, '浏览器无外部网络请求：' + json.dumps(unexpected, ensure_ascii=False))
                    check(not report['errors'], '浏览器全程无 pageerror：' + json.dumps(report['errors'], ensure_ascii=False))
                    check(not report['denied_external_connections'] and not report['denied_production_access'], 'Python 审计钩子未记录外部连接或正式数据访问')
                    report['checks'].append('所有验收操作均在隔离 FastAPI/SQLite 实例与本地临时网络中完成。')
                    report['passed'] = True
                    browser.close()
                    browser = None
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
                    next(fixture, None)
                finally:
                    from app.main import app as imported_app
                    app.state.engine.dispose()
                    imported_app.state.engine.dispose()
    except Exception as error:
        report['passed'] = False
        report['errors'].append(f'{type(error).__name__}: {error}')
        traceback.print_exc()
    finally:
        (destination / 'browser-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': report['passed'], 'checks': len(report['checks']), 'errors': report['errors']}, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
