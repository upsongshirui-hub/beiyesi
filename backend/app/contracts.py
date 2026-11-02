"""Shared public M1 contracts. IDs are opaque; fields never grant permissions."""
from typing import Literal

from pydantic import BaseModel


class ClassView(BaseModel):
    id: str
    name: str
    term: str
    members: int
    pending_count: int
    join_code_version: int


class ClassroomList(BaseModel):
    items: list[ClassView]


class JoinRequestView(BaseModel):
    id: str
    classroom_id: str
    classroom_name: str
    status: Literal['pending', 'approved', 'rejected', 'cancelled']
    revision_no: int
    requested_at: str
    decision_reason: str | None


class TeacherJoinRequestView(JoinRequestView):
    student_member_id: str
    student_number: str | None
    display_name: str


class ClassroomMemberView(BaseModel):
    member_id: str
    display_name: str
    student_number: str | None
    joined_at: str


class ClassroomMemberList(BaseModel):
    items: list[ClassroomMemberView]


class StudentRequestList(BaseModel):
    items: list[JoinRequestView]


class TeacherRequestList(BaseModel):
    items: list[TeacherJoinRequestView]


class StudentClass(BaseModel):
    id: str
    name: str
    term: str
    teacher: str
    members: int
    courses: list[str]


class StudentDashboard(BaseModel):
    courses: list[dict]
    progress: dict
    classes: list[StudentClass]
    recent: list[dict]


class RosterRowView(BaseModel):
    row_no: int
    student_number: str
    display_name: str
    validation_status: Literal['new', 'existing', 'created', 'error']
    error_code: str | None
    result_member_id: str | None


class RosterView(BaseModel):
    import_id: str
    status: Literal['preview_ready', 'committing', 'completed', 'completed_with_errors', 'failed']
    preview_sha256: str
    source_filename: str
    summary: dict[str, int]
    rows: list[RosterRowView]


class MemberView(BaseModel):
    id: str
    member_id: str
    user_id: str
    login_name: str
    display_name: str
    role: Literal['admin', 'teacher', 'student']
    student_number: str | None
    status: Literal['pending', 'active', 'disabled']


class MemberList(BaseModel):
    items: list[MemberView]


class AuditLogView(BaseModel):
    id: str
    action: str
    target_type: str
    target_id: str | None
    actor_member_id: str | None
    actor_name: str | None
    created_at: str


class AuditLogList(BaseModel):
    items: list[AuditLogView]
