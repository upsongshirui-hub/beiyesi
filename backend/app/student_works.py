"""Student works: students submit, the classroom teacher reviews, approved works appear on the public gallery.

A work is one uploaded file (an HTML demonstration page or a Jupyter notebook) plus three short texts that
explain it: the question, the method or evidence, and the findings. Uploaded files are untrusted. They are only
ever returned as a document whose Content-Security-Policy sandboxes it into an opaque origin, so its scripts can
run but cannot read the platform's cookies, call its API with the visitor's session, or navigate the page.
No model or supplier call is made here.
"""
import base64
from collections import OrderedDict
from datetime import timezone
import gzip
import hashlib
import struct
import threading
from html import escape
import json
import re
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import undefer

from .core import AppError, audit, begin_idempotency, finish_idempotency, get_db, require_roles
from .notebook_runner import RUNNER_BAR, RUNNER_CONNECT, RUNNER_STYLE, runner_html
from .models import Classroom, ClassroomMember, StudentWork, TenantMember, utcnow

router = APIRouter()
MAX_FILE = 4 * 1024 * 1024
MAX_BODY = MAX_FILE + 64 * 1024
SUBJECTS = ('economics', 'finance', 'accounting', 'international-trade', 'management', 'marketing',
            'econometrics', 'economic-data-mining', 'other')
Subject = Literal[SUBJECTS]
KIND_LABEL = {'html': 'HTML 互动演示', 'ipynb': 'Jupyter 笔记本'}
# Scripts may come from CDNs (charts, maths); nothing may reach the platform. `sandbox` without
# allow-same-origin turns the document into an opaque origin even when opened directly.
# Work downloads and new tabs are allowed; any new tabs inherit the sandbox.
# the popup still lands on a page that applies its own policy, and every student file on this origin is served sandboxed.
SANDBOX_CSP = ("sandbox allow-scripts allow-popups allow-modals allow-downloads; default-src 'none'; "
               "script-src 'unsafe-inline' 'unsafe-eval' https:; style-src 'unsafe-inline' https:; "
               "img-src data: blob: https:; font-src data: https:; media-src data: blob: https:; "
               "connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")
# A notebook page may additionally fetch the in-browser Python runtime (see notebook_runner.py) and nothing else.
NOTEBOOK_CSP = SANDBOX_CSP.replace("connect-src 'none'", f"connect-src {RUNNER_CONNECT}")
# On the public gallery, large notebook charts are served as separate, lazily loaded images from this server.
PUBLIC_NOTEBOOK_CSP = NOTEBOOK_CSP.replace('img-src data: blob: https:', "img-src 'self' data: blob: https:")


class CleanModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    @field_validator('*', mode='before')
    @classmethod
    def no_control_characters(cls, value):
        if isinstance(value, str) and any(ord(c) < 32 and c not in '\n\r\t' for c in value):
            raise ValueError('Control character')
        return value


class WorkText(CleanModel):
    subject: Subject
    title: str = Field(min_length=2, max_length=60)
    question: str = Field(min_length=4, max_length=600)
    method: str = Field(default='', max_length=1200)
    findings: str = Field(default='', max_length=1200)


class FilePart(BaseModel):
    model_config = ConfigDict(extra='forbid')
    file_name: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1)


class NewWork(WorkText):
    classroom_id: str = Field(min_length=1, max_length=36)
    file_name: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1)


class WorkUpdate(WorkText):
    revision: int = Field(ge=1, strict=True)
    file_name: str | None = Field(default=None, max_length=160)
    content: str | None = None


class Withdraw(CleanModel):
    revision: int = Field(ge=1, strict=True)


class Review(CleanModel):
    decision: Literal['approve', 'return', 'hide']
    revision: int = Field(ge=1, strict=True)
    highlight: str = Field(default='', max_length=300)
    improve: str = Field(default='', max_length=300)
    reason: str = Field(default='', max_length=600)
    featured: bool = False


async def read_json(request: Request, model):
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
        raise AppError(415, 'JSON_REQUIRED', '请以 JSON 格式提交')
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise AppError(413, 'WORK_TOO_LARGE', '文件超过 4 MB，请压缩图片或拆分后再提交')
        body.extend(chunk)
    try:
        return model.model_validate_json(bytes(body))
    except ValidationError as exc:
        fields = sorted({'.'.join(map(str, e['loc'])) for e in exc.errors()})
        raise AppError(422, 'INVALID_WORK', '作品信息不完整或格式不对，请检查后再提交', {'fields': fields}) from None


async def new_work_body(request: Request):
    return await read_json(request, NewWork)


async def update_body(request: Request):
    return await read_json(request, WorkUpdate)


def checked_file(file_name: str, content: str):
    """Return (kind, clean name, size, sha256) or raise a readable error."""
    name = re.sub(r'[\\/\x00-\x1f]', '_', file_name.strip())[-160:] or 'work'
    lower = name.lower()
    kind = 'html' if lower.endswith(('.html', '.htm')) else 'ipynb' if lower.endswith('.ipynb') else None
    if not kind:
        raise AppError(422, 'UNSUPPORTED_FILE', '目前只支持 HTML 演示页（.html）和 Jupyter 笔记本（.ipynb）')
    data = content.encode('utf-8')
    if len(data) > MAX_FILE:
        raise AppError(413, 'WORK_TOO_LARGE', '文件超过 4 MB，请压缩图片或拆分后再提交')
    if kind == 'ipynb':
        try:
            notebook = json.loads(content)
        except ValueError:
            raise AppError(422, 'INVALID_NOTEBOOK', '这个 .ipynb 文件无法读取，请在 Jupyter 中重新保存后上传') from None
        if not isinstance(notebook, dict) or not isinstance(notebook.get('cells'), list):
            raise AppError(422, 'INVALID_NOTEBOOK', '这个 .ipynb 文件缺少单元格内容，请在 Jupyter 中重新保存后上传')
    elif '<' not in content:
        raise AppError(422, 'INVALID_HTML', '这个 HTML 文件里没有网页内容，请确认上传的是导出的 .html 页面')
    return kind, name, len(data), hashlib.sha256(data).hexdigest()


# ---------- Rendering an uploaded file for viewing ----------
NOTEBOOK_STYLE = """
body{margin:0;padding:28px clamp(16px,4vw,48px) 60px;font:15px/1.75 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;color:#1f3a2f;background:#fbfaf5}
.cell{max-width:980px;margin:0 auto 18px}
.md h1,.md h2,.md h3{font-family:Georgia,"Songti SC",serif;line-height:1.35}
.md img{max-width:100%}
.md table,.out table{border-collapse:collapse;font-size:13px}
.md td,.md th,.out td,.out th{border:1px solid #d8dfd3;padding:4px 8px}
.code{position:relative;border-radius:8px;background:#f0f3ec;border:1px solid #dde4d8}
.code::before{content:attr(data-n);position:absolute;left:-46px;top:10px;width:40px;text-align:right;font:12px/1 Consolas,monospace;color:#8a9a8f}
pre{margin:0;padding:12px 14px;overflow-x:auto;font:13px/1.6 Consolas,"SFMono-Regular",monospace;white-space:pre}
.out{margin-top:6px;padding:4px 2px;overflow-x:auto}
.out pre{padding:6px 2px;white-space:pre-wrap}
.out img{max-width:100%;height:auto}
.err pre{color:#9c3326}
@media(max-width:700px){.code::before{display:none}}
"""
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')


def _text(value):
    return ''.join(value) if isinstance(value, list) else str(value or '')


def render_notebook(content: str, images=None) -> str:
    # images: when a dict is given, large PNG/JPEG outputs are moved into it and referenced by URL (see public_view).
    from markdown_it import MarkdownIt
    md = MarkdownIt('commonmark', {'html': True}).enable('table')
    notebook = json.loads(content)
    meta = notebook.get('metadata') if isinstance(notebook.get('metadata'), dict) else {}
    language = str(((meta.get('kernelspec') or {}).get('language') or (meta.get('language_info') or {}).get('name') or 'python')).lower()
    runnable = language == 'python'
    parts = []
    for cell in notebook.get('cells', []):
        if not isinstance(cell, dict):
            continue
        kind, source = cell.get('cell_type'), _text(cell.get('source'))
        if kind == 'markdown':
            parts.append(f'<section class="cell md">{md.render(source)}</section>')
        elif kind == 'code':
            n = cell.get('execution_count')
            editable = ' class="src" contenteditable="plaintext-only" spellcheck="false"' if runnable else ' class="src"'
            button = '<button type="button" class="run" aria-label="运行这个单元格" title="运行（Shift+Enter）">▶</button>' if runnable else ''
            html = [f'<section class="cell py"><div class="code" data-n="[{escape(str(n)) if n else " "}]"><pre{editable}>{escape(source)}</pre>{button}</div><div class="outs">']
            for out in cell.get('outputs', []) or []:
                if not isinstance(out, dict):
                    continue
                if out.get('output_type') == 'stream':
                    html.append(f'<div class="out"><pre>{escape(ANSI.sub("", _text(out.get("text"))))}</pre></div>')
                elif out.get('output_type') == 'error':
                    trace = '\n'.join(_text(line) for line in out.get('traceback', []))
                    html.append(f'<div class="out err"><pre>{escape(ANSI.sub("", trace))}</pre></div>')
                else:
                    data = out.get('data') or {}
                    if 'text/html' in data:
                        html.append(f'<div class="out">{_text(data["text/html"])}</div>')
                    elif 'image/png' in data or 'image/jpeg' in data:
                        mime = 'image/png' if 'image/png' in data else 'image/jpeg'
                        payload = re.sub(r'\s', '', _text(data[mime]))
                        if re.fullmatch(r'[A-Za-z0-9+/=]*', payload):
                            html.append(f'<div class="out">{_image_tag(mime, payload, images)}</div>')
                    elif 'image/svg+xml' in data:
                        html.append(f'<div class="out">{_text(data["image/svg+xml"])}</div>')
                    elif 'text/plain' in data:
                        html.append(f'<div class="out"><pre>{escape(_text(data["text/plain"]))}</pre></div>')
            html.append('</div></section>')
            parts.append(''.join(html))
        elif kind == 'raw':
            parts.append(f'<section class="cell"><pre>{escape(source)}</pre></section>')
    runner = runnable and any('class="cell py"' in p for p in parts)
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<style>{NOTEBOOK_STYLE}{RUNNER_STYLE if runner else ""}</style></head><body>{RUNNER_BAR if runner else ""}'
            f'{"".join(parts) or "<p>这个笔记本没有内容。</p>"}{runner_html() if runner else ""}</body></html>')


LAZY_IMAGE_MIN = 8 * 1024


def _image_size(mime, data):
    """Pixel size from the file header, so a lazily loaded image keeps its place on the page."""
    try:
        if mime == 'image/png' and data[:8] == b'\x89PNG\r\n\x1a\n':
            return struct.unpack('>II', data[16:24])
        if mime == 'image/jpeg' and data[:2] == b'\xff\xd8':
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    return None
                marker, length = data[i + 1], struct.unpack('>H', data[i + 2:i + 4])[0]
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack('>HH', data[i + 5:i + 9])
                    return w, h
                i += 2 + length
    except (struct.error, IndexError):
        return None
    return None


def _image_tag(mime, payload, images):
    if images is not None and len(payload) > LAZY_IMAGE_MIN:
        try:
            data = base64.b64decode(payload, validate=True)
        except ValueError:
            data = b''
        size = _image_size(mime, data) if data else None
        if size:
            name = hashlib.sha256(data).hexdigest()[:24] + ('.png' if mime == 'image/png' else '.jpg')
            images[name] = (mime, data)
            return f'<img alt="" loading="lazy" decoding="async" width="{size[0]}" height="{size[1]}" src="__IMG__/{name}">'
    return f'<img alt="" src="data:{mime};base64,{payload}">'


def _etag(body: bytes):
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'


def _send(request, body: bytes, etag: str, gz: bytes | None, headers: dict):
    """Send a work page: 304 when the browser already has it, gzip when the browser accepts it."""
    headers = {**headers, 'ETag': etag, 'Vary': 'Accept-Encoding'}
    if request is not None and etag in request.headers.get('if-none-match', ''):
        return Response(status_code=304, headers=headers)
    if request is not None and gz is not None and 'gzip' in request.headers.get('accept-encoding', ''):
        return Response(gz, media_type='text/html; charset=utf-8', headers={**headers, 'Content-Encoding': 'gzip'})
    return Response(body, media_type='text/html; charset=utf-8', headers=headers)


# Rendered public pages, keyed by the stored file, so repeat visits skip rendering and compression.
_PUBLIC = OrderedDict()
_PUBLIC_LOCK = threading.Lock()
PUBLIC_CACHE_SIZE = 6


def public_view(row):
    """(body, gzip body, etag, images) of an approved work as shown on the public gallery."""
    key = (row.id, hashlib.sha256(row.content.encode('utf-8')).hexdigest())
    with _PUBLIC_LOCK:
        if key in _PUBLIC:
            _PUBLIC.move_to_end(key)
            return _PUBLIC[key]
    images = {}
    if row.file_kind == 'html':
        body = row.content.encode('utf-8')
    else:
        base = f'/api/v1/public/gallery/{quote(row.id)}/image'
        body = render_notebook(row.content, images).replace('src="__IMG__/', f'src="{base}/').encode('utf-8')
    view = (body, gzip.compress(body, 6), _etag(body), images)
    with _PUBLIC_LOCK:
        _PUBLIC[key] = view
        while len(_PUBLIC) > PUBLIC_CACHE_SIZE:
            _PUBLIC.popitem(last=False)
    return view


def sandboxed(row, request=None) -> Response:
    body = (row.content if row.file_kind == 'html' else render_notebook(row.content)).encode('utf-8')
    return _send(request, body, _etag(body), gzip.compress(body, 6) if request is not None else None, {
        'Content-Security-Policy': SANDBOX_CSP if row.file_kind == 'html' else NOTEBOOK_CSP,
        'Cache-Control': 'private, no-cache', 'Cross-Origin-Resource-Policy': 'same-origin'})


# ---------- Shapes returned to each side ----------
def iso(value):
    return value.astimezone(timezone.utc).isoformat() if value else None


def surname(name):
    return (name or '').strip()[:1]


def summary(row, classroom_name=''):
    return {'id': row.id, 'title': row.title, 'subject': row.subject, 'file_kind': row.file_kind,
            'type': KIND_LABEL[row.file_kind], 'file_name': row.file_name, 'file_size': row.file_size,
            'classroom_id': row.classroom_id, 'classroom_name': classroom_name, 'status': row.status,
            'revision': row.revision, 'question': row.question, 'method': row.method, 'findings': row.findings,
            'submitted_at': iso(row.submitted_at), 'reviewed_at': iso(row.reviewed_at),
            'review': {'highlight': row.review_highlight, 'improve': row.review_improve},
            'return_reason': row.return_reason, 'featured': row.featured}


def names(db, tenant_id, ids):
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return dict(db.execute(select(TenantMember.id, TenantMember.display_name)
                           .where(TenantMember.tenant_id == tenant_id, TenantMember.id.in_(ids))).all())


def classroom_names(db, tenant_id, ids):
    ids = set(ids)
    if not ids:
        return {}
    return dict(db.execute(select(Classroom.id, Classroom.name)
                           .where(Classroom.tenant_id == tenant_id, Classroom.id.in_(ids))).all())


def own_work(db, member, work_id, content=False):
    query = select(StudentWork).where(StudentWork.tenant_id == member.tenant_id, StudentWork.id == work_id,
                                      StudentWork.student_member_id == member.id)
    row = db.scalar(query.options(undefer(StudentWork.content)) if content else query)
    if not row:
        raise AppError(404, 'WORK_NOT_FOUND', '没有找到这件作品')
    return row


def check_revision(row, revision):
    if row.revision != revision:
        raise AppError(409, 'WORK_CHANGED', '这件作品刚刚有了新的变化，请刷新后再操作')


# ---------- Student ----------
@router.get('/student/works')
def student_works(member=Depends(require_roles('student')), db=Depends(get_db)):
    rooms = db.execute(select(Classroom.id, Classroom.name).join(
        ClassroomMember, (ClassroomMember.classroom_id == Classroom.id) & (ClassroomMember.tenant_id == Classroom.tenant_id))
        .where(ClassroomMember.tenant_id == member.tenant_id, ClassroomMember.member_id == member.id,
               ClassroomMember.status == 'active', Classroom.status == 'active').order_by(Classroom.created_at)).all()
    rows = list(db.scalars(select(StudentWork).where(
        StudentWork.tenant_id == member.tenant_id, StudentWork.student_member_id == member.id,
        StudentWork.status != 'withdrawn').order_by(StudentWork.submitted_at.desc())))
    labels = classroom_names(db, member.tenant_id, [r.classroom_id for r in rows])
    return {'classrooms': [{'id': i, 'name': n} for i, n in rooms],
            'items': [summary(r, labels.get(r.classroom_id, '')) for r in rows]}


@router.post('/student/works', status_code=201)
def submit_work(request: Request, payload: NewWork = Depends(new_work_body),
                member=Depends(require_roles('student')), db=Depends(get_db)):
    data = payload.model_dump()
    replay = begin_idempotency(db, request, member, data)
    if replay:
        return replay
    joined = db.scalar(select(ClassroomMember.id).join(
        Classroom, (Classroom.id == ClassroomMember.classroom_id) & (Classroom.tenant_id == ClassroomMember.tenant_id))
        .where(ClassroomMember.tenant_id == member.tenant_id, ClassroomMember.classroom_id == payload.classroom_id,
               ClassroomMember.member_id == member.id, ClassroomMember.status == 'active', Classroom.status == 'active'))
    if not joined:
        raise AppError(403, 'CLASSROOM_REQUIRED', '只能提交到你已加入的班级，请先加入班级')
    kind, name, size, sha = checked_file(payload.file_name, payload.content)
    now = utcnow()
    row = StudentWork(tenant_id=member.tenant_id, classroom_id=payload.classroom_id, student_member_id=member.id,
                      subject=payload.subject, title=payload.title, question=payload.question, method=payload.method,
                      findings=payload.findings, file_kind=kind, file_name=name, file_size=size, file_sha256=sha,
                      content=payload.content, status='pending', revision=1, submitted_at=now, updated_at=now)
    db.add(row)
    db.flush()
    bundles.mirror(db,row)
    audit(db, member, 'student_work.submitted', 'student_work', row.id, {'file_kind': kind, 'file_size': size})
    result = summary(row, classroom_names(db, member.tenant_id, [row.classroom_id]).get(row.classroom_id, ''))
    finish_idempotency(db, request, member, data, result, 201)
    db.commit()
    return result


@router.put('/student/works/{work_id}')
def resubmit_work(work_id: str, payload: WorkUpdate = Depends(update_body),
                  member=Depends(require_roles('student')), db=Depends(get_db)):
    row = own_work(db, member, work_id, content=True)
    check_revision(row, payload.revision)
    current=bundles.latest(db,row)
    if current and not current.snapshot.get('legacy'):
        raise AppError(409,'WORK_LOCKED','请上传新版本作品包')
    if row.status not in {'pending', 'returned'}:
        raise AppError(409, 'WORK_LOCKED', '已通过或已撤下的作品不能再修改；如需更新，请重新提交一件作品')
    if (payload.file_name is None) != (payload.content is None):
        raise AppError(422, 'INVALID_WORK', '更换文件时需要同时提供文件名和内容')
    if payload.content is not None:
        kind, name, size, sha = checked_file(payload.file_name, payload.content)
        row.file_kind, row.file_name, row.file_size, row.file_sha256, row.content = kind, name, size, sha, payload.content
    row.subject, row.title, row.question = payload.subject, payload.title, payload.question
    row.method, row.findings = payload.method, payload.findings
    previous = row.status
    row.status, row.revision, row.return_reason = 'pending', row.revision + 1, ''
    row.submitted_at = row.updated_at = utcnow()
    bundles.mirror(db,row)
    audit(db, member, 'student_work.resubmitted', 'student_work', row.id, {'previous_status': previous, 'revision': row.revision})
    db.commit()
    return summary(row, classroom_names(db, member.tenant_id, [row.classroom_id]).get(row.classroom_id, ''))


@router.post('/student/works/{work_id}/withdraw')
def withdraw_work(work_id: str, payload: Withdraw, member=Depends(require_roles('student')), db=Depends(get_db)):
    row = own_work(db, member, work_id)
    check_revision(row, payload.revision)
    if row.status not in {'pending', 'returned'}:
        raise AppError(409, 'WORK_LOCKED', '只有待审核或需修改的作品可以撤回')
    bundles.claim(db,row,payload.revision)
    previous=bundles.pub(db,row);current=bundles.latest(db,row)
    if current and (not previous or current.id!=previous.id):
        current.status='withdrawn';current.expires=utcnow()
    row.status, row.revision, row.updated_at = 'withdrawn', row.revision + 1, utcnow()
    if previous:
        bundles.restore_summary(db,row,previous)
    audit(db, member, 'student_work.withdrawn', 'student_work', row.id, {'revision': row.revision})
    db.commit()
    return {'id': row.id, 'status': row.status, 'revision': row.revision}


@router.get('/student/works/{work_id}/content', include_in_schema=False)
def student_content(work_id: str, request: Request, member=Depends(require_roles('student')), db=Depends(get_db)):
    row=own_work(db,member,work_id,content=True);v=bundles.latest(db,row)
    return bundles.bundle_redirect(db,row,True) if v and not v.snapshot.get('legacy') else sandboxed(row,request)


# ---------- Teacher ----------
def reviewable(member):
    query = select(StudentWork).where(StudentWork.tenant_id == member.tenant_id, StudentWork.status != 'withdrawn')
    if member.role == 'teacher':
        mine = select(Classroom.id).where(Classroom.tenant_id == member.tenant_id, Classroom.teacher_member_id == member.id)
        query = query.where(StudentWork.classroom_id.in_(mine))
    return query


def teacher_work(db, member, work_id, content=False):
    query = reviewable(member).where(StudentWork.id == work_id)
    row = db.scalar(query.options(undefer(StudentWork.content)) if content else query)
    if not row:
        raise AppError(404, 'WORK_NOT_FOUND', '没有找到这件作品，或它不属于你的班级')
    return row


def teacher_item(db, member, rows):
    people = names(db, member.tenant_id, [r.student_member_id for r in rows])
    labels = classroom_names(db, member.tenant_id, [r.classroom_id for r in rows])
    return [{**summary(r, labels.get(r.classroom_id, '')), 'student_name': people.get(r.student_member_id, '')} for r in rows]


@router.get('/teacher/works')
def teacher_works(status: Literal['pending', 'approved', 'returned', 'hidden', 'all'] = 'pending',
                  classroom_id: str = Query(default='', max_length=36),
                  member=Depends(require_roles('teacher', 'admin')), db=Depends(get_db)):
    query = reviewable(member)
    if classroom_id:
        query = query.where(StudentWork.classroom_id == classroom_id)
    scope = query.subquery()
    counts = dict(db.execute(select(scope.c.status, func.count()).group_by(scope.c.status)).all())
    if status != 'all':
        query = query.where(StudentWork.status == status)
    rows = list(db.scalars(query.order_by(StudentWork.submitted_at.desc()).limit(300)))
    return {'counts': {k: counts.get(k, 0) for k in ('pending', 'approved', 'returned', 'hidden')},
            'items': teacher_item(db, member, rows)}


@router.get('/teacher/works/{work_id}/content', include_in_schema=False)
def teacher_content(work_id: str, request: Request, member=Depends(require_roles('teacher', 'admin')), db=Depends(get_db)):
    row=teacher_work(db,member,work_id,content=True);v=bundles.latest(db,row)
    return bundles.bundle_redirect(db,row,True) if v and not v.snapshot.get('legacy') else sandboxed(row,request)


@router.post('/teacher/works/{work_id}/review')
def review_work(work_id: str, payload: Review, member=Depends(require_roles('teacher', 'admin')), db=Depends(get_db)):
    row = teacher_work(db, member, work_id)
    check_revision(row, payload.revision)
    bundles.claim(db,row,payload.revision)
    previous = row.status
    if payload.decision == 'approve':
        if row.status not in {'pending', 'hidden'}:
            raise AppError(409, 'WORK_NOT_PENDING', '这件作品不在待审核状态')
        if not (payload.highlight or payload.improve):
            raise AppError(422, 'REVIEW_REQUIRED', '通过前请至少写一句点评：一个亮点，或一个可改进之处')
        row.status, row.review_highlight, row.review_improve = 'approved', payload.highlight, payload.improve
        row.featured, row.return_reason = payload.featured, ''
    elif payload.decision == 'return':
        if row.status != 'pending':
            raise AppError(409, 'WORK_NOT_PENDING', '这件作品不在待审核状态')
        if not payload.reason:
            raise AppError(422, 'REASON_REQUIRED', '请写明需要修改的地方，学生会看到这段说明')
        row.status, row.return_reason, row.featured = 'returned', payload.reason, False
    else:
        if row.status != 'approved':
            raise AppError(409, 'WORK_NOT_APPROVED', '只有已展出的作品可以撤下')
        row.status, row.featured = 'hidden', False
    row.reviewer_member_id, row.reviewed_at = member.id, utcnow()
    row.revision, row.updated_at = row.revision + 1, utcnow()
    bundles.reviewed(db,row,payload.decision)
    audit(db, member, 'student_work.reviewed', 'student_work', row.id,
          {'decision': payload.decision, 'previous_status': previous, 'status': row.status, 'revision': row.revision})
    db.commit()
    return teacher_item(db, member, [row])[0]


# ---------- Public gallery ----------
def public_item(row, people, labels):
    return {'id': row.id, 'title': row.title, 'subject': row.subject, 'file_kind': row.file_kind,
            'type': KIND_LABEL[row.file_kind], 'author': surname(people.get(row.student_member_id)) + '同学',
            'className': labels.get(row.classroom_id, ''), 'teacher': surname(people.get(row.reviewer_member_id)) or '任课',
            'submittedAt': row.submitted_at.date().isoformat(), 'approvedAt': row.reviewed_at.date().isoformat(),
            'question': row.question, 'method': row.method, 'findings': row.findings,
            'review': {'highlight': row.review_highlight, 'improve': row.review_improve}, 'featured': row.featured}


@router.get('/public/gallery')
def public_gallery(request: Request, db=Depends(get_db)):
    tenant_id = request.app.state.settings.tenant_id
    from .models import StudentWorkVersion
    from .work_social import social_counts_map
    pairs = db.execute(select(StudentWork, StudentWorkVersion).join(StudentWorkVersion, (
        (StudentWorkVersion.id == StudentWork.published_version_id) & (StudentWorkVersion.work_id == StudentWork.id)))
        .where(StudentWork.tenant_id == tenant_id, StudentWorkVersion.status == 'approved')
        .order_by(StudentWork.updated_at.desc()).limit(500)).all()
    rows = [bundles.public_row(db, row) for row, _ in pairs]
    people = names(db, tenant_id, [r.student_member_id for r in rows] + [r.reviewer_member_id for r in rows])
    labels = classroom_names(db, tenant_id, [r.classroom_id for r in rows])
    social = social_counts_map(db, tenant_id, [r.id for r in rows])
    return {'items': [dict(public_item(r, people, labels), live_domains=r.live_domains,
                           social=social.get(r.id, {'likes': 0, 'saves': 0, 'comments': 0})) for r in rows]}


@router.get('/public/gallery/{work_id}/content', include_in_schema=False)
def public_content(work_id: str, request: Request, db=Depends(get_db)):
    w,v=bundles.get_public(db,request,work_id)
    if not v.snapshot.get('legacy'):
        return bundles.bundle_redirect(db,w,download=False)
    from types import SimpleNamespace
    row=SimpleNamespace(id=w.id,file_name=v.entry,file_kind='ipynb' if v.entry.lower().endswith('.ipynb') else 'html',content=v.legacy_content)
    body, gz, etag, _ = public_view(row)
    # Revalidated on every visit (so a withdrawn work disappears at once) but only re-sent when it changed;
    # the gallery dialog and the full-page view therefore download a work once.
    return _send(request, body, etag, gz, {
        'Content-Security-Policy': SANDBOX_CSP if row.file_kind == 'html' else PUBLIC_NOTEBOOK_CSP,
        'Cache-Control': 'private, no-cache', 'Cross-Origin-Resource-Policy': 'same-origin'})


@router.get('/public/gallery/{work_id}/image/{name}', include_in_schema=False)
def public_image(work_id: str, name: str, request: Request, db=Depends(get_db)):
    # A chart from an approved notebook. Named by its content hash, so it never changes and may be cached.
    w,v=bundles.get_public(db,request,work_id)
    if not v.snapshot.get('legacy'):
        raise AppError(404,'WORK_NOT_FOUND','文件不可用')
    from types import SimpleNamespace
    row=SimpleNamespace(id=w.id,file_name=v.entry,file_kind='ipynb' if v.entry.lower().endswith('.ipynb') else 'html',content=v.legacy_content)
    image = public_view(row)[3].get(name) if row else None
    if not image:
        raise AppError(404, 'WORK_NOT_FOUND', '这件作品尚未公开或已撤下')
    # Requested by the sandboxed (opaque-origin) notebook page, hence cross-origin for CORP.
    return Response(image[1], media_type=image[0], headers={
        'Cache-Control': 'no-store', 'Cross-Origin-Resource-Policy': 'cross-origin'})


@router.get('/public/gallery/{work_id}/file', include_in_schema=False)
def public_file(work_id: str, request: Request, db=Depends(get_db)):
    # The original upload, as an attachment, so a visitor can open the notebook in their own Jupyter.
    w,v=bundles.get_public(db,request,work_id)
    if not v.snapshot.get('legacy'):
        return bundles.bundle_redirect(db,w,download=True)
    from types import SimpleNamespace
    row=SimpleNamespace(id=w.id,file_name=v.entry,file_kind='ipynb' if v.entry.lower().endswith('.ipynb') else 'html',content=v.legacy_content)
    media = 'application/x-ipynb+json' if row.file_kind == 'ipynb' else 'text/plain'
    fallback = f'work.{row.file_kind}'
    return Response(row.content.encode('utf-8'), media_type=f'{media}; charset=utf-8', headers={
        'Content-Disposition': f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(row.file_name)}",
        'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})


from . import work_bundles as bundles  # import after schema definitions
