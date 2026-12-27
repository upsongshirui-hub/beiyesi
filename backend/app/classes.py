"""Class ownership, direct enrolment by class code, and legacy approvals."""
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .core import AppError, audit, get_db, require_roles
from .contracts import ClassroomList, ClassroomMemberList, StudentDashboard, StudentRequestList, TeacherRequestList
from .models import (Classroom, ClassroomJoinRequest, ClassroomMember, TenantMember, utcnow)

router = APIRouter()


class CreateClass(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    term: str = Field(default='', max_length=60)


class Apply(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    join_code: str = Field(min_length=6, max_length=16)


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: str = Field(pattern='^(approved|rejected)$')
    expected_revision_no: int = Field(ge=1)
    reason: str = Field(default='', max_length=500)


class Version(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision_no: int = Field(ge=1)


def owned(db, actor, class_id):
    item = db.scalar(select(Classroom).where(Classroom.id == class_id, Classroom.tenant_id == actor.tenant_id, Classroom.teacher_member_id == actor.id).with_for_update())
    if not item or item.status != 'active':
        raise AppError(404, 'CLASSROOM_NOT_FOUND', '班级不存在或你没有管理权限。')
    return item


def class_view(db, item):
    count = db.scalar(select(func.count()).select_from(ClassroomMember).where(ClassroomMember.tenant_id == item.tenant_id, ClassroomMember.classroom_id == item.id, ClassroomMember.status == 'active'))
    pending = db.scalar(select(func.count()).select_from(ClassroomJoinRequest).where(ClassroomJoinRequest.tenant_id == item.tenant_id, ClassroomJoinRequest.classroom_id == item.id, ClassroomJoinRequest.status == 'pending'))
    return {'id': item.id, 'name': item.name, 'term': item.term, 'members': count, 'pending_count': pending, 'join_code_version': item.join_code_version}


def request_view(db, item, teacher=False):
    classroom = db.get(Classroom, item.classroom_id)
    result = {'id': item.id, 'classroom_id': item.classroom_id, 'classroom_name': classroom.name, 'status': item.status, 'revision_no': item.revision_no, 'requested_at': item.requested_at.isoformat(), 'decision_reason': item.decision_reason}
    if teacher:
        student = db.get(TenantMember, item.student_member_id)
        result.update(student_member_id=student.id, student_number=student.student_number, display_name=student.display_name)
    return result


def new_code():
    return ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(8))


def code_hash(code):
    return hashlib.sha256(code.encode()).hexdigest()


@router.get('/classrooms', response_model=ClassroomList)
def list_classes(db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    return {'items': [class_view(db, c) for c in db.scalars(select(Classroom).where(Classroom.tenant_id == actor.tenant_id, Classroom.teacher_member_id == actor.id, Classroom.status == 'active').order_by(Classroom.created_at.desc()))]}


@router.post('/classrooms')
def create_class(body: CreateClass, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .core import begin_idempotency, finish_idempotency
    previous = begin_idempotency(db, request, actor, body.model_dump())
    if previous is not None:
        return previous
    code = new_code()
    classroom = Classroom(tenant_id=actor.tenant_id, teacher_member_id=actor.id, name=body.name, term=body.term, join_code_hash=code_hash(code), join_code_version=1, join_code_expires_at=utcnow()+timedelta(days=30), status='active')
    db.add(classroom)
    db.flush()
    audit(db, actor, 'classroom.created', 'classroom', classroom.id)
    result = class_view(db, classroom)
    finish_idempotency(db, request, actor, body.model_dump(), result)
    db.commit()
    # Only the hash is stored. A retry returns class metadata; rotate if the code was lost.
    return {**result, 'join_code': code}


@router.post('/classrooms/{class_id}/join-code')
def rotate_code(class_id: str, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .core import begin_idempotency, finish_idempotency
    item = owned(db, actor, class_id)
    previous = begin_idempotency(db, request, actor, {})
    if previous is not None:
        return previous
    code = new_code()
    item.join_code_hash = code_hash(code)
    item.join_code_version += 1
    item.join_code_expires_at = utcnow()+timedelta(days=30)
    result = {'classroom_id': item.id, 'join_code_version': item.join_code_version, 'expires_at': item.join_code_expires_at.isoformat()}
    audit(db, actor, 'classroom.code_rotated', 'classroom', item.id)
    finish_idempotency(db, request, actor, {}, result)
    db.commit()
    return {**result, 'join_code': code}


@router.delete('/classrooms/{class_id}')
def delete_class(class_id: str, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    """软删除教师自己的班级：停用班级与班级码、结束活跃成员关系并取消待审申请，保留历史审计与学生作品关联。"""
    from .core import begin_idempotency, finish_idempotency
    payload = {'classroom_id': class_id}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    item = owned(db, actor, class_id)
    now = utcnow()
    item.status = 'deleted'
    item.join_code_expires_at = now
    for req in db.scalars(select(ClassroomJoinRequest).where(
        ClassroomJoinRequest.tenant_id == actor.tenant_id,
        ClassroomJoinRequest.classroom_id == item.id,
        ClassroomJoinRequest.status == 'pending',
    ).with_for_update()):
        req.status = 'cancelled'
        req.revision_no += 1
        req.cancelled_at = now
        req.decision_reason = '班级已删除。'
    for membership in db.scalars(select(ClassroomMember).where(
        ClassroomMember.tenant_id == actor.tenant_id,
        ClassroomMember.classroom_id == item.id,
        ClassroomMember.status == 'active',
    ).with_for_update()):
        membership.status = 'removed'
        membership.ended_at = now
    result = {'classroom_id': item.id, 'classroom_name': item.name, 'status': 'deleted'}
    audit(db, actor, 'classroom.deleted', 'classroom', item.id, {'name': item.name})
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result


@router.post('/classroom-join-requests')
def apply(body: Apply, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('student'))):
    from .core import begin_idempotency, finish_idempotency
    # Do not persist raw class codes in idempotency/audit records.
    payload = {'join_code_hash': code_hash(body.join_code.upper())}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    item = db.scalar(select(Classroom).where(Classroom.tenant_id == actor.tenant_id, Classroom.join_code_hash == payload['join_code_hash'], Classroom.status == 'active').with_for_update())
    if not item or (item.join_code_expires_at and item.join_code_expires_at <= utcnow()):
        raise AppError(422, 'INVALID_JOIN_CODE', '课程／班级码无效或已过期，请向老师核对。')
    membership = db.scalar(select(ClassroomMember).where(ClassroomMember.tenant_id == actor.tenant_id, ClassroomMember.classroom_id == item.id, ClassroomMember.member_id == actor.id).with_for_update())
    if membership and membership.status == 'active':
        # A retry must not replace the original approval, join date or audit trail.
        result = {'classroom_id': item.id, 'classroom_name': item.name, 'status': 'approved', 'already_member': True}
    else:
        pending = db.scalar(select(ClassroomJoinRequest).where(ClassroomJoinRequest.tenant_id == actor.tenant_id, ClassroomJoinRequest.classroom_id == item.id, ClassroomJoinRequest.student_member_id == actor.id, ClassroomJoinRequest.status == 'pending').with_for_update())
        if pending is None:
            pending = ClassroomJoinRequest(tenant_id=actor.tenant_id, classroom_id=item.id, student_member_id=actor.id, join_code_version=item.join_code_version, status='approved', revision_no=1)
            db.add(pending)
        else:
            pending.status = 'approved'
            pending.revision_no += 1
            pending.join_code_version = item.join_code_version
        pending.decided_at = utcnow()
        pending.reviewer_member_id = None
        pending.decision_reason = '通过教师提供的课程／班级码加入。'
        db.flush()
        if membership is None:
            membership = ClassroomMember(tenant_id=actor.tenant_id, classroom_id=item.id, member_id=actor.id)
            db.add(membership)
        membership.status = 'active'
        membership.approved_join_request_id = pending.id
        membership.joined_at = pending.decided_at
        membership.ended_at = None
        audit(db, actor, 'classroom.joined_with_code', 'classroom_join_request', pending.id)
        result = {**request_view(db, pending), 'already_member': False}
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result


@router.get('/student/classroom-join-requests', response_model=StudentRequestList)
def my_requests(db: Session = Depends(get_db), actor=Depends(require_roles('student'))):
    return {'items': [request_view(db, i) for i in db.scalars(select(ClassroomJoinRequest).where(ClassroomJoinRequest.tenant_id == actor.tenant_id, ClassroomJoinRequest.student_member_id == actor.id).order_by(ClassroomJoinRequest.requested_at.desc()).limit(200))]}


@router.get('/classrooms/{class_id}/join-requests', response_model=TeacherRequestList)
def list_requests(class_id: str, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    owned(db, actor, class_id)
    return {'items': [request_view(db, i, teacher=True) for i in db.scalars(select(ClassroomJoinRequest).where(ClassroomJoinRequest.tenant_id == actor.tenant_id, ClassroomJoinRequest.classroom_id == class_id).order_by(ClassroomJoinRequest.requested_at.desc()).limit(1000))]}


@router.get('/classrooms/{class_id}/members', response_model=ClassroomMemberList)
def list_members(class_id: str, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    owned(db, actor, class_id)
    rows = db.execute(select(ClassroomMember, TenantMember).join(TenantMember,
        (TenantMember.id == ClassroomMember.member_id) & (TenantMember.tenant_id == ClassroomMember.tenant_id)
    ).where(ClassroomMember.tenant_id == actor.tenant_id, ClassroomMember.classroom_id == class_id,
        ClassroomMember.status == 'active').order_by(ClassroomMember.joined_at, ClassroomMember.id))
    return {'items': [{'member_id': student.id, 'display_name': student.display_name,
        'student_number': student.student_number, 'joined_at': membership.joined_at.isoformat()}
        for membership, student in rows]}


@router.get('/classrooms/{class_id}/learning-analytics')
def learning_analytics(class_id: str, course_id: str | None = None, section_id: str | None = None,
                       db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .learning_analytics import classroom_learning_analytics
    classroom = owned(db, actor, class_id)
    return classroom_learning_analytics(db, actor, classroom, course_id, section_id)


@router.get('/classrooms/{class_id}/learning-analytics/assessments')
def assessment_analytics(class_id: str, course_id: str | None = None,
                         section_id: str | None = None, knowledge_point: str | None = None,
                         db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .learning_analytics import classroom_assessment_analytics
    classroom = owned(db, actor, class_id)
    return classroom_assessment_analytics(db, actor, classroom, course_id, section_id, knowledge_point)


@router.get('/classrooms/{class_id}/learning-analytics/experiments')
def experiment_analytics(class_id: str, course_id: str | None = None, chapter_no: int | None = None,
                         db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .learning_analytics import classroom_experiment_analytics
    classroom = owned(db, actor, class_id)
    return classroom_experiment_analytics(db, actor, classroom, course_id, chapter_no)


@router.get('/classrooms/{class_id}/learning-analytics/experiments/detail')
def experiment_student_detail(class_id: str, member_id: str, course_id: str,
                              db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .learning_analytics import classroom_experiment_student_detail
    classroom = owned(db, actor, class_id)
    return classroom_experiment_student_detail(db, actor, classroom, member_id, course_id)


def find_request(db, actor, request_id, teacher):
    if teacher:
        # Use the same class -> request lock order as direct enrolment. This also
        # serializes legacy approvals with code rotation and fresh enrolment.
        classroom_id = db.scalar(select(ClassroomJoinRequest.classroom_id).where(ClassroomJoinRequest.id == request_id, ClassroomJoinRequest.tenant_id == actor.tenant_id))
        if not classroom_id:
            raise AppError(404, 'JOIN_REQUEST_NOT_FOUND', '申请不存在或没有访问权限。')
        owned(db, actor, classroom_id)
    item = db.scalar(select(ClassroomJoinRequest).where(ClassroomJoinRequest.id == request_id, ClassroomJoinRequest.tenant_id == actor.tenant_id).with_for_update())
    if not item or (not teacher and item.student_member_id != actor.id):
        raise AppError(404, 'JOIN_REQUEST_NOT_FOUND', '申请不存在或没有访问权限。')
    return item


@router.post('/classroom-join-requests/{request_id}/decision')
def decide(request_id: str, body: Decision, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('teacher'))):
    from .core import begin_idempotency, finish_idempotency
    item = find_request(db, actor, request_id, True)
    previous = begin_idempotency(db, request, actor, body.model_dump())
    if previous is not None:
        return previous
    if item.status != 'pending' or item.revision_no != body.expected_revision_no:
        raise AppError(409, 'JOIN_REQUEST_STATE_CONFLICT', '申请已更新，请刷新后重试。')
    student = db.get(TenantMember, item.student_member_id)
    if body.decision == 'approved' and (student.status != 'active' or student.user.status != 'active'):
        raise AppError(409, 'STUDENT_INACTIVE', '学生账号已停用，无法审核通过。')
    item.status = body.decision
    item.revision_no += 1
    item.reviewer_member_id = actor.id
    item.decision_reason = body.reason.strip()
    item.decided_at = utcnow()
    if body.decision == 'approved':
        membership = db.scalar(select(ClassroomMember).where(ClassroomMember.tenant_id == actor.tenant_id, ClassroomMember.classroom_id == item.classroom_id, ClassroomMember.member_id == student.id).with_for_update())
        if membership is None:
            membership = ClassroomMember(tenant_id=actor.tenant_id, classroom_id=item.classroom_id, member_id=student.id)
            db.add(membership)
        membership.status = 'active'
        membership.approved_join_request_id = item.id
        membership.joined_at = utcnow()
        membership.ended_at = None
    audit(db, actor, 'classroom.join_'+body.decision, 'classroom_join_request', item.id)
    result = request_view(db, item, teacher=True)
    finish_idempotency(db, request, actor, body.model_dump(), result)
    db.commit()
    return result


@router.post('/classroom-join-requests/{request_id}/cancel')
def cancel(request_id: str, body: Version, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('student'))):
    from .core import begin_idempotency, finish_idempotency
    item = find_request(db, actor, request_id, False)
    previous = begin_idempotency(db, request, actor, body.model_dump())
    if previous is not None:
        return previous
    if item.status != 'pending' or item.revision_no != body.expected_revision_no:
        raise AppError(409, 'JOIN_REQUEST_STATE_CONFLICT', '申请已处理，无法取消。')
    item.status = 'cancelled'
    item.revision_no += 1
    item.cancelled_at = utcnow()
    audit(db, actor, 'classroom.join_cancelled', 'classroom_join_request', item.id)
    result = request_view(db, item)
    finish_idempotency(db, request, actor, body.model_dump(), result)
    db.commit()
    return result


@router.post('/student/classrooms/{class_id}/leave')
def leave_class(class_id: str, request: Request, db: Session = Depends(get_db), actor=Depends(require_roles('student'))):
    """允许学生主动退出已加入的班级，保留历史入班申请与作品审计记录。"""
    from .core import begin_idempotency, finish_idempotency
    payload = {'classroom_id': class_id}
    previous = begin_idempotency(db, request, actor, payload)
    if previous is not None:
        return previous
    membership = db.scalar(select(ClassroomMember).where(
        ClassroomMember.tenant_id == actor.tenant_id,
        ClassroomMember.classroom_id == class_id,
        ClassroomMember.member_id == actor.id,
    ).with_for_update())
    if not membership or membership.status != 'active':
        raise AppError(404, 'CLASSROOM_MEMBERSHIP_NOT_FOUND', '你当前不在该班级中。')
    membership.status = 'left'
    membership.ended_at = utcnow()
    classroom = db.get(Classroom, class_id)
    audit(db, actor, 'classroom.left', 'classroom_member', membership.id, {'classroom_id': class_id})
    result = {'classroom_id': class_id, 'classroom_name': classroom.name if classroom else '', 'status': 'left'}
    finish_idempotency(db, request, actor, payload, result)
    db.commit()
    return result


@router.get('/student/dashboard', response_model=StudentDashboard)
def dashboard(db: Session = Depends(get_db), actor=Depends(require_roles('student'))):
    memberships = db.scalars(select(ClassroomMember).where(ClassroomMember.tenant_id == actor.tenant_id, ClassroomMember.member_id == actor.id, ClassroomMember.status == 'active'))
    classes = []
    for membership in memberships:
        item = db.get(Classroom, membership.classroom_id)
        if item.status != 'active':
            continue
        teacher = db.get(TenantMember, item.teacher_member_id)
        view = class_view(db, item)
        classes.append({'id': item.id, 'name': item.name, 'term': item.term, 'teacher': teacher.display_name, 'members': view['members'], 'courses': []})
    from .courses import dashboard_courses
    return dashboard_courses(db, actor, classes)
