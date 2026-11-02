"""M1 relational schema. UUID strings keep SQLite and PostgreSQL compatible."""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, JSON, String, Text, UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


def utcnow():
    return datetime.now(timezone.utc)


def new_id():
    return str(uuid4())


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("UTC-aware datetime required")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Tenant(Base, Identity):
    __tablename__ = "tenant"
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="active")


class UserAccount(Base, Identity):
    __tablename__ = "user_account"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    login_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    must_set_password: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("tenant_id", "login_name"), UniqueConstraint("tenant_id", "id"),
                     Index("uq_user_account_phone", "tenant_id", "phone", unique=True),
                     CheckConstraint("status IN ('pending','active','disabled')"))


class TenantMember(Base, Identity):
    __tablename__ = "tenant_member"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(36))
    role: Mapped[str] = mapped_column(String(20))
    student_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    display_name: Mapped[str] = mapped_column(String(120))
    provisioning_source: Mapped[str] = mapped_column(String(30), default="admin_created")
    status: Mapped[str] = mapped_column(String(20), default="active")
    user: Mapped[UserAccount] = relationship()
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "user_id"], ["user_account.tenant_id", "user_account.id"]),
                     UniqueConstraint("tenant_id", "id"), UniqueConstraint("tenant_id", "user_id"),
                     UniqueConstraint("tenant_id", "student_number"),
                     CheckConstraint("role IN ('admin','teacher','student')"))


class RegistrationChallenge(Base, Identity):
    __tablename__ = "registration_challenge"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    phone: Mapped[str] = mapped_column(String(20))
    role: Mapped[str] = mapped_column(String(20))
    code_hash: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (Index("ix_registration_challenge_phone", "tenant_id", "phone"),
                     CheckConstraint("role IN ('teacher','student')"),)


class ActivationToken(Base, Identity):
    __tablename__ = "activation_token"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(String(36))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(36))
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),)


class AuthSession(Base, Identity):
    __tablename__ = "auth_session"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(String(36))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),)


class AuthThrottle(Base):
    __tablename__ = "auth_throttle"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    window_started_at: Mapped[datetime] = mapped_column(UTCDateTime)


class RosterImport(Base, Identity):
    __tablename__ = "student_roster_import"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    created_by: Mapped[str] = mapped_column(String(36))
    source_filename: Mapped[str] = mapped_column(String(250))
    preview_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="preview_ready")
    committed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    rows: Mapped[list["RosterRow"]] = relationship(back_populates="batch", order_by="RosterRow.row_no")
    __table_args__ = (UniqueConstraint("tenant_id", "id"),
                     ForeignKeyConstraint(["tenant_id", "created_by"], ["tenant_member.tenant_id", "tenant_member.id"]))


class RosterRow(Base, Identity):
    __tablename__ = "student_roster_import_row"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    import_id: Mapped[str] = mapped_column(String(36))
    row_no: Mapped[int] = mapped_column(Integer)
    student_number: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    validation_status: Mapped[str] = mapped_column(String(30))
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    result_member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    normalized_data_json: Mapped[dict] = mapped_column(JSON, default=dict)
    batch: Mapped[RosterImport] = relationship(back_populates="rows", foreign_keys=[tenant_id, import_id])
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "import_id"], ["student_roster_import.tenant_id", "student_roster_import.id"]),
                     ForeignKeyConstraint(["tenant_id", "result_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
                     UniqueConstraint("import_id", "row_no"))


class Classroom(Base, Identity):
    __tablename__ = "classroom"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    teacher_member_id: Mapped[str] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(String(160))
    term: Mapped[str] = mapped_column(String(80), default="")
    join_code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    join_code_version: Mapped[int] = mapped_column(Integer, default=1)
    join_code_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    __table_args__ = (UniqueConstraint("tenant_id", "id"),
                     ForeignKeyConstraint(["tenant_id", "teacher_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]))


class ClassroomJoinRequest(Base, Identity):
    __tablename__ = "classroom_join_request"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    classroom_id: Mapped[str] = mapped_column(String(36))
    student_member_id: Mapped[str] = mapped_column(String(36))
    join_code_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    revision_no: Mapped[int] = mapped_column(Integer, default=1)
    reviewer_member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (UniqueConstraint("tenant_id", "id"),
                     ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
                     ForeignKeyConstraint(["tenant_id", "student_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
                     ForeignKeyConstraint(["tenant_id", "reviewer_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
                     CheckConstraint("status IN ('pending','approved','rejected','cancelled')"),
                     Index("uq_pending_join", "tenant_id", "classroom_id", "student_member_id", unique=True,
                           sqlite_where=text("status = 'pending'"), postgresql_where=text("status = 'pending'")))


class ClassroomMember(Base, Identity):
    __tablename__ = "classroom_member"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    classroom_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(String(36))
    approved_join_request_id: Mapped[str] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), default="active")
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (UniqueConstraint("tenant_id", "classroom_id", "member_id"),
                     ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
                     ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
                     ForeignKeyConstraint(["tenant_id", "approved_join_request_id"], ["classroom_join_request.tenant_id", "classroom_join_request.id"]),
                     CheckConstraint("status IN ('active','left','removed')"))


class AuditLog(Base, Identity):
    __tablename__ = "audit_log"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), index=True)
    actor_member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str] = mapped_column(String(80))
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class IdempotencyRecord(Base, Identity):
    __tablename__ = "idempotency_record"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(String(36))
    operation: Mapped[str] = mapped_column(String(240))
    key: Mapped[str] = mapped_column(String(128))
    request_sha256: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, default=200)
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
                     UniqueConstraint("tenant_id", "member_id", "operation", "key"))


class PublishedCourse(Base, Identity):
    """The immutable student-facing snapshot currently published by a teacher."""

    __tablename__ = "published_course"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    course_id: Mapped[str] = mapped_column(String(160))
    teacher_member_id: Mapped[str] = mapped_column(String(36))
    version: Mapped[str] = mapped_column(String(160))
    lesson_json: Mapped[dict] = mapped_column(JSON)
    used_versions_json: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="published")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("tenant_id", "course_id"),
                     ForeignKeyConstraint(["tenant_id", "teacher_member_id"],
                                          ["tenant_member.tenant_id", "tenant_member.id"]),
                     CheckConstraint("status IN ('published','withdrawn')"))


class PublishedRelease(Base, Identity):
    """发布历史：每次发布一行，供教师回滚（T6.3）。

    `published_course` 只保存**当前**快照，本表保存全部历史版本。
    回滚**不是**复活旧版本号：`(课程, 版本)` 唯一约束与学生进度按版本隔离都要求
    版本号单调，因此回滚产出一个**新版本**（内容等于历史版本），并用
    `restored_from` 记录它来自哪个版本——历史因此仍然可追溯。
    """

    __tablename__ = "published_release"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    course_id: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(160))
    teacher_member_id: Mapped[str] = mapped_column(String(36))
    lesson_json: Mapped[dict] = mapped_column(JSON)
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    restored_from: Mapped[str | None] = mapped_column(String(160), nullable=True)
    __table_args__ = (UniqueConstraint("tenant_id", "course_id", "version"),
                      ForeignKeyConstraint(["tenant_id", "course_id"],
                                           ["published_course.tenant_id", "published_course.course_id"]),
                      ForeignKeyConstraint(["tenant_id", "teacher_member_id"],
                                           ["tenant_member.tenant_id", "tenant_member.id"]))


class ReadingProgress(Base, Identity):
    """Per-student reading position, isolated by course version and release scene."""

    __tablename__ = "reading_progress"
    tenant_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(160))
    scene: Mapped[str] = mapped_column(String(180))
    version: Mapped[str] = mapped_column(String(160))
    completed_json: Mapped[list] = mapped_column(JSON, default=list)
    resume: Mapped[str] = mapped_column(String(160), default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (ForeignKeyConstraint(["tenant_id", "member_id"],
                                           ["tenant_member.tenant_id", "tenant_member.id"]),
                     ForeignKeyConstraint(["tenant_id", "course_id"],
                                          ["published_course.tenant_id", "published_course.course_id"]),
                     UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version"))
