"""Admin-only roster staging. Importing accounts never enrolls students."""
import csv
import hashlib
import io
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from typing import Literal

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .core import AppError, audit, begin_idempotency, finish_idempotency, get_db, require_roles
from .contracts import AuditLogList, MemberList, MemberView, RosterView
from .models import AuditLog, AuthSession, RosterImport, RosterRow, Tenant, TenantMember, UserAccount, utcnow

router = APIRouter()
MAX_BYTES = 2_000_000
MAX_ROWS = 1000


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def parse_roster(raw, filename):
    suffix = Path(filename).suffix.lower()
    if suffix == '.csv':
        try:
            content = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise AppError(422, 'CSV_ENCODING', 'CSV 请保存为 UTF-8 编码，或上传 XLSX。')
        try:
            reader = csv.reader(io.StringIO(content))
            rows = []
            for row in reader:
                if len(rows) > MAX_ROWS:
                    raise AppError(422, 'ROSTER_TOO_LARGE', '每批最多导入 1000 名学生。')
                rows.append(row)
        except csv.Error:
            raise AppError(422, 'INVALID_CSV', 'CSV 格式不正确。')
    elif suffix == '.xlsx':
        book = None
        try:
            with ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > 20_000_000 or len(z.infolist()) > 500:
                    raise AppError(422, 'XLSX_TOO_LARGE', '表格解压后过大，请拆分后导入。')
            book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
            sheet = book.active
            if sheet.max_column > 10 or sheet.max_row > MAX_ROWS + 1:
                raise AppError(422, 'ROSTER_TOO_LARGE', '每批最多 1000 行、10 列，请使用两列名单模板。')
            rows = []
            for row in sheet.iter_rows():
                if any(c.data_type == 'f' for c in row):
                    raise AppError(422, 'ROSTER_FORMULA', '名单不能包含公式，请粘贴为纯文本后重试。')
                rows.append([c.value for c in row])
        except AppError:
            raise
        except Exception:
            raise AppError(422, 'INVALID_XLSX', '无法读取此 XLSX，请使用标准名单模板。')
        finally:
            if book is not None:
                book.close()
    else:
        raise AppError(422, 'ROSTER_FILE_TYPE', '只支持 UTF-8 CSV 或 XLSX。')
    if not rows:
        raise AppError(422, 'EMPTY_ROSTER', '名单没有内容。')
    aliases = {'学号': 'student_number', '姓名': 'display_name', 'student_number': 'student_number', 'display_name': 'display_name'}
    headings = [aliases.get(str(x).strip(), '') for x in rows[0]]
    if len(headings) != 2 or set(headings) != {'student_number', 'display_name'}:
        raise AppError(422, 'ROSTER_HEADERS', '名单需要且只需要两列：学号、姓名（或 student_number、display_name）。')
    result = []
    for index, values in enumerate(rows[1:], 2):
        if not any(v is not None and str(v).strip() for v in values):
            continue
        record = dict(zip(headings, values))
        number, name = record.get('student_number'), record.get('display_name')
        error = None
        # XLSX numeric student IDs may already have lost their leading zero.
        if not isinstance(number, str):
            error = 'STUDENT_NUMBER_MUST_BE_TEXT'
        number = str(number or '').strip()
        name = str(name or '').strip()
        if len(values) != 2:
            error = 'COLUMN_COUNT'
        if not re.fullmatch(r'[A-Za-z0-9_.-]{2,64}', number) or not 1 <= len(name) <= 100:
            error = 'INVALID_ROW'
        result.append({'row_no': index, 'student_number': number, 'display_name': name, 'error_code': error})
    if not result:
        raise AppError(422, 'EMPTY_ROSTER', '名单没有学生行。')
    if len(result) > MAX_ROWS:
        raise AppError(422, 'ROSTER_TOO_LARGE', '每批最多导入 1000 名学生。')
    counts = Counter(r['student_number'].casefold() for r in result)
    for row in result:
        if counts[row['student_number'].casefold()] > 1:
            row['error_code'] = 'DUPLICATE_STUDENT_NUMBER'
    return result


def match_student(db, tenant_id, number, name):
    student = db.scalar(select(TenantMember).where(TenantMember.tenant_id == tenant_id, TenantMember.student_number == number))
    if student:
        if student.role != 'student' or student.display_name != name:
            return 'error', 'IDENTITY_CONFLICT', None
        if student.status != 'active' or student.user.status == 'disabled':
            return 'error', 'ACCOUNT_DISABLED', None
        return 'existing', None, student.id
    # Username namespaces are shared by teachers and students in this pilot.
    account = db.scalar(select(UserAccount).where(UserAccount.tenant_id == tenant_id, UserAccount.login_name == number.casefold()))
    if account:
        return 'error', 'LOGIN_NAME_CONFLICT', None
    return 'new', None, None


def batch_view(db, batch):
    rows = list(db.scalars(select(RosterRow).where(RosterRow.import_id == batch.id).order_by(RosterRow.row_no)))
    return {'import_id': batch.id, 'status': batch.status, 'preview_sha256': batch.preview_sha256, 'source_filename': batch.source_filename, 'summary': dict(Counter(r.validation_status for r in rows)), 'rows': [{'row_no': r.row_no, 'student_number': r.student_number, 'display_name': r.display_name, 'validation_status': r.validation_status, 'error_code': r.error_code, 'result_member_id': r.result_member_id} for r in rows]}


def get_batch(db, actor, import_id):
    batch = db.scalar(select(RosterImport).where(RosterImport.id == import_id, RosterImport.tenant_id == actor.tenant_id).with_for_update())
    if batch is None:
        raise AppError(404, 'IMPORT_NOT_FOUND', '找不到该名单批次。')
    return batch


@router.post('/student-roster-imports', response_model=RosterView)
async def preview_upload(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    from .core import begin_idempotency, finish_idempotency
    raw = await file.read(MAX_BYTES+1)
    if len(raw) > MAX_BYTES:
        raise AppError(413, 'ROSTER_TOO_LARGE', '名单文件最多 2 MB。')
    filename = Path((file.filename or '').replace('\\', '/')).name[:180]
    payload = {'file_sha256': hashlib.sha256(raw).hexdigest(), 'filename': filename}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    records = parse_roster(raw, filename)
    for row in records:
        if row['error_code']:
            row.update(validation_status='error', result_member_id=None)
        else:
            status, error, member_id = match_student(db, actor.tenant_id, row['student_number'], row['display_name'])
            row.update(validation_status=status, error_code=error, result_member_id=member_id)
    batch = RosterImport(tenant_id=actor.tenant_id, created_by=actor.id, source_filename=filename, preview_sha256=digest(records), status='preview_ready')
    db.add(batch)
    db.flush()
    for row in records:
        db.add(RosterRow(tenant_id=actor.tenant_id, import_id=batch.id, **row))
    db.flush()
    audit(db, actor, 'roster.previewed', 'roster_import', batch.id, {'row_count': len(records)})
    result = batch_view(db, batch)
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result


@router.get('/student-roster-imports/{import_id}/preview', response_model=RosterView)
def preview(import_id: str, db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    return batch_view(db, get_batch(db, actor, import_id))


class Commit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    preview_sha256: str = Field(pattern='^[a-f0-9]{64}$')


@router.post('/student-roster-imports/{import_id}/commit', response_model=RosterView)
def commit_import(import_id: str, body: Commit, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    from .core import begin_idempotency, finish_idempotency
    batch = get_batch(db, actor, import_id)
    previous = begin_idempotency(db, request, actor, body.model_dump())
    if previous is not None:
        return previous
    if batch.preview_sha256 != body.preview_sha256:
        raise AppError(409, 'IMPORT_PREVIEW_CHANGED', '预览已变化，请重新核对名单。')
    if batch.status not in ('completed', 'completed_with_errors'):
        # Serialize account provisioning across different imports for this school.
        db.scalar(select(Tenant).where(Tenant.id == actor.tenant_id).with_for_update())
        batch.status = 'committing'
        rows = list(db.scalars(select(RosterRow).where(RosterRow.import_id == batch.id).order_by(RosterRow.row_no)))
        for row in rows:
            if row.validation_status == 'error':
                continue
            status, error, member_id = match_student(db, actor.tenant_id, row.student_number, row.display_name)
            if status == 'new':
                account = UserAccount(tenant_id=actor.tenant_id, login_name=row.student_number.casefold(), status='pending', must_set_password=True)
                db.add(account)
                db.flush()
                student = TenantMember(tenant_id=actor.tenant_id, user_id=account.id, role='student', student_number=row.student_number, display_name=row.display_name, provisioning_source='roster_import', status='active')
                db.add(student)
                db.flush()
                member_id = student.id
                status = 'created'
                audit(db, actor, 'student.created', 'tenant_member', member_id, {'import_id': batch.id})
            row.validation_status, row.error_code, row.result_member_id = status, error, member_id
        batch.status = 'completed_with_errors' if any(r.validation_status == 'error' for r in rows) else 'completed'
        batch.committed_at = utcnow()
        audit(db, actor, 'roster.committed', 'roster_import', batch.id)
    db.flush()
    result = batch_view(db, batch)
    finish_idempotency(db, request, actor, body.model_dump(), result)
    db.commit()
    return result


@router.get('/admin/members', response_model=MemberList)
def list_members(role: str | None = None, status: str | None = None, q: str | None = None,
                 db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    stmt = select(TenantMember).where(TenantMember.tenant_id == actor.tenant_id)
    if role:
        if role not in ('teacher', 'student', 'admin'):
            raise AppError(422, 'INVALID_ROLE', '身份类型无效。')
        stmt = stmt.where(TenantMember.role == role)
    if status and status not in ('pending', 'active', 'disabled'):
        raise AppError(422, 'INVALID_STATUS', '账号状态无效。')
    query = (q or '').strip()
    if len(query) > 80:
        raise AppError(422, 'QUERY_TOO_LONG', '搜索内容最多 80 个字符。')
    if status or query:
        stmt = stmt.join(UserAccount)
    if status:
        stmt = stmt.where(UserAccount.status == status)
    if query:
        stmt = stmt.where(or_(
            TenantMember.display_name.contains(query, autoescape=True),
            UserAccount.login_name.contains(query.casefold(), autoescape=True),
            TenantMember.student_number.contains(query, autoescape=True),
        ))
    return {'items': [{'id': m.id, 'member_id': m.id, 'user_id': m.user_id, 'login_name': m.user.login_name, 'display_name': m.display_name, 'role': m.role, 'student_number': m.student_number, 'status': m.user.status} for m in db.scalars(stmt.order_by(TenantMember.created_at.desc()).limit(2000))]}


class MemberStatusUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['active', 'disabled']


class StudentInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    student_number: str = Field(min_length=2, max_length=64, pattern=r'^[A-Za-z0-9_.-]+$')
    display_name: str = Field(min_length=1, max_length=100)


@router.get('/admin/student-roster-template')
def student_roster_template(actor=Depends(require_roles('admin'))):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '学生名单'
    sheet.append(['学号', '姓名'])
    sheet.append(['001001', '张同学'])
    sheet.append(['001002', '李同学'])
    sheet.column_dimensions['A'].width = 18
    sheet.column_dimensions['B'].width = 20
    for cell in sheet['A'][1:]:
        cell.number_format = '@'
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return Response(content=output.getvalue(),
                    media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="student-roster-template.xlsx"'})


@router.post('/admin/students', response_model=MemberView, status_code=201)
def create_student(payload: StudentInput, request: Request,
                   db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    data = payload.model_dump()
    previous = begin_idempotency(db, request, actor, data)
    if previous is not None:
        return previous
    number = payload.student_number.strip()
    name = payload.display_name.strip()
    if not re.fullmatch(r'[A-Za-z0-9_.-]{2,64}', number) or not name:
        raise AppError(422, 'INVALID_STUDENT_INPUT', '学号或姓名格式不正确。')
    login_name = number.casefold()
    db.scalar(select(Tenant).where(Tenant.id == actor.tenant_id).with_for_update())
    if db.scalar(select(TenantMember).where(TenantMember.tenant_id == actor.tenant_id,
                                            TenantMember.student_number == number)):
        raise AppError(409, 'STUDENT_NUMBER_EXISTS', '该学号已存在。')
    if db.scalar(select(UserAccount).where(UserAccount.tenant_id == actor.tenant_id,
                                           UserAccount.login_name == login_name)):
        raise AppError(409, 'LOGIN_NAME_EXISTS', '该账号名称已被占用。')
    user = UserAccount(tenant_id=actor.tenant_id, login_name=login_name, status='pending',
                       must_set_password=True)
    db.add(user)
    db.flush()
    student = TenantMember(tenant_id=actor.tenant_id, user_id=user.id, role='student',
                           student_number=number, display_name=name,
                           provisioning_source='admin_created', status='active')
    db.add(student)
    db.flush()
    result = {'id': student.id, 'member_id': student.id, 'user_id': user.id,
              'login_name': login_name, 'display_name': student.display_name,
              'role': student.role, 'student_number': student.student_number,
              'status': user.status}
    audit(db, actor, 'student.created', 'tenant_member', student.id,
          {'student_number': number})
    finish_idempotency(db, request, actor, data, result, 201)
    db.commit()
    return result


@router.get('/admin/audit-logs', response_model=AuditLogList)
def list_audit_logs(db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    rows = db.execute(select(AuditLog, TenantMember.display_name).outerjoin(
        TenantMember,
        and_(TenantMember.tenant_id == actor.tenant_id,
             TenantMember.id == AuditLog.actor_member_id),
    ).where(AuditLog.tenant_id == actor.tenant_id)
      .order_by(AuditLog.created_at.desc()).limit(100)).all()
    return {'items': [{
        'id': log.id,
        'action': log.action,
        'target_type': log.target_type,
        'target_id': log.target_id,
        'actor_member_id': log.actor_member_id,
        'actor_name': actor_name,
        'created_at': log.created_at.isoformat(),
    } for log, actor_name in rows]}


@router.post('/admin/members/{member_id}/status', response_model=MemberView)
def set_member_status(member_id: str, payload: MemberStatusUpdate, request: Request,
                      db: Session = Depends(get_db), actor=Depends(require_roles('admin'))):
    previous = begin_idempotency(db, request, actor, payload.model_dump())
    if previous is not None:
        return previous
    target = db.scalar(select(TenantMember).where(
        TenantMember.id == member_id, TenantMember.tenant_id == actor.tenant_id).with_for_update())
    if not target:
        raise AppError(404, 'MEMBER_NOT_FOUND', '成员不存在。')
    if target.role == 'admin':
        raise AppError(403, 'ADMIN_STATUS_FORBIDDEN', '管理员账号状态须通过受控管理流程变更。')
    # Share the credential row lock with activation/reset so status changes
    # cannot race an account's password initialization on PostgreSQL.
    user = db.scalar(select(UserAccount).where(
        UserAccount.id == target.user_id,
        UserAccount.tenant_id == actor.tenant_id,
    ).with_for_update().execution_options(populate_existing=True))
    current = user.status
    if current == 'pending' and payload.status == 'active':
        raise AppError(409, 'ACCOUNT_ACTIVATION_REQUIRED', '待激活账号须先使用一次性激活码设置密码。')
    # Re-enabling an unactivated account restores its invitation, never creates
    # a login-ready account. The administrator can then issue a fresh code.
    user.status = ('pending' if payload.status == 'active' and
                   (user.must_set_password or not user.password_hash) else payload.status)
    target.status = payload.status
    if payload.status == 'disabled':
        db.execute(update(AuthSession).where(
            AuthSession.tenant_id == actor.tenant_id,
            AuthSession.member_id == target.id,
            AuthSession.revoked_at.is_(None),
        ).values(revoked_at=utcnow()))
    result = {'id': target.id, 'member_id': target.id, 'user_id': target.user_id,
              'login_name': target.user.login_name, 'display_name': target.display_name,
              'role': target.role, 'student_number': target.student_number,
              'status': target.user.status}
    audit(db, actor, 'member.status_changed', 'tenant_member', target.id,
          {'from': current, 'to': user.status})
    finish_idempotency(db, request, actor, payload.model_dump(), result)
    db.commit()
    return result
