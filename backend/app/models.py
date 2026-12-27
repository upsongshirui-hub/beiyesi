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


class AcademyLibrary(Base):
    """One student-visible library snapshot per tenant, shared across majors."""

    __tablename__ = "academy_library"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), primary_key=True)
    scholars: Mapped[list] = mapped_column(JSON, default=list)
    works: Mapped[list] = mapped_column(JSON, default=list)
    graph: Mapped[dict] = mapped_column(JSON, default=dict)


class AcademyLibraryDraft(Base):
    __tablename__ = "academy_library_draft"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"), primary_key=True)
    content: Mapped[dict] = mapped_column(JSON)


class AcademyAsset(Base, Identity):
    __tablename__ = "academy_asset"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    member_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(12))
    digest: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(200))
    metadata_json: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        UniqueConstraint("member_id", "kind", "digest"),
        CheckConstraint("kind IN ('pdf','portrait')"),
    )


class AcademyClassResource(Base, Identity):
    __tablename__ = "academy_class_resource"
    tenant_id: Mapped[str] = mapped_column(String(36))
    classroom_id: Mapped[str] = mapped_column(String(36), index=True)
    catalog_work_id: Mapped[str | None] = mapped_column(String(80))
    pdf_asset_id: Mapped[str | None] = mapped_column(ForeignKey("academy_asset.id"), index=True)
    book_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(300), default="")
    author: Mapped[str] = mapped_column(String(200), default="")
    scholar: Mapped[str | None] = mapped_column(String(80))
    question: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
        CheckConstraint("catalog_work_id IS NULL OR pdf_asset_id IS NULL"),
    )


class AcademyShelf(Base):
    __tablename__ = "academy_shelf"
    member_id: Mapped[str] = mapped_column(ForeignKey("tenant_member.id", ondelete="CASCADE"), primary_key=True)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    books: Mapped[list] = mapped_column(JSON, default=list)
    personal_books: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")


class AcademyBookRecommendation(Base, Identity):
    __tablename__ = "academy_book_recommendation"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(String(36))
    book_id: Mapped[str] = mapped_column(String(36))
    book: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    work_id: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"], ondelete="CASCADE"),
        UniqueConstraint("member_id", "book_id"),
    )


class AcademyCourseGraph(Base):
    __tablename__ = "academy_course_graph"
    publication_id: Mapped[str] = mapped_column(ForeignKey("published_course.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[str] = mapped_column(String(160), primary_key=True)
    graph: Mapped[dict] = mapped_column(JSON)


class AcademyStudentPoint(Base, Identity):
    __tablename__ = "academy_student_point"
    publication_id: Mapped[str] = mapped_column(ForeignKey("published_course.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("tenant_member.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(36))
    explanation: Mapped[str] = mapped_column(String(1500))
    formula: Mapped[str] = mapped_column(String(400), default="")
    anchor: Mapped[str | None] = mapped_column(String(160))
    __table_args__ = (UniqueConstraint("publication_id", "member_id", "name"),)


class AcademySession(Base, Identity):
    """学者会客厅的个人会话存档，班级讨论与个人会话按 context 区分。"""

    __tablename__ = "academy_session"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("tenant_member.id", ondelete="CASCADE"))
    scholar: Mapped[str] = mapped_column(String(80))
    mode: Mapped[str] = mapped_column(String(20))
    context: Mapped[str] = mapped_column(String(36), default="", server_default="")
    messages: Mapped[list] = mapped_column(JSON, default=list)
    board: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (UniqueConstraint("member_id", "scholar", "mode", "context", name="uq_academy_session_context"),)


class AcademyMark(Base):
    """学生对知识点的掌握标记。scope 为 library 或 course:<课程>:<版本>。"""

    __tablename__ = "academy_mark"
    member_id: Mapped[str] = mapped_column(ForeignKey("tenant_member.id", ondelete="CASCADE"), primary_key=True)
    scope: Mapped[str] = mapped_column(String(240), primary_key=True)
    concept: Mapped[str] = mapped_column(String(160), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    practiced: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PracticeAssignment(Base, Identity):
    """教师把实践包布置给班级：截止时间、参数覆盖与评分权重。"""

    __tablename__ = "practice_assignment"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    classroom_id: Mapped[str] = mapped_column(String(36), index=True)
    teacher_member_id: Mapped[str] = mapped_column(String(36))
    package: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    note: Mapped[str] = mapped_column(Text, default="")
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="active")
    __table_args__ = (CheckConstraint("status IN ('active','closed')"),)


class PracticeAttempt(Base, Identity):
    """一次实践作答。场景进度、变量、决策记录与评分都存放在 state 中。"""

    __tablename__ = "practice_attempt"
    tenant_id: Mapped[str] = mapped_column(String(36), index=True)
    member_id: Mapped[str] = mapped_column(ForeignKey("tenant_member.id", ondelete="CASCADE"), index=True)
    package: Mapped[str] = mapped_column(String(80))
    assignment_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    seed: Mapped[int] = mapped_column(Integer)
    scene: Mapped[str] = mapped_column(String(80))
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="active")
    score: Mapped[float | None] = mapped_column(nullable=True)
    ending: Mapped[str] = mapped_column(String(80), default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (CheckConstraint("status IN ('active','finished','abandoned')"),)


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


class SiteFeedback(Base, Identity):
    """Private website responses; visitor-selected role is not an authorization."""

    __tablename__ = "site_feedback"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    kind: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(10))
    answers_json: Mapped[dict] = mapped_column(JSON)
    client_hash: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="new")
    internal_note: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(["tenant_id", "updated_by"], ["tenant_member.tenant_id", "tenant_member.id"]),
        CheckConstraint("kind IN ('feedback','survey')"),
        CheckConstraint("status IN ('new','in_progress','resolved','archived')"),
        CheckConstraint("revision >= 1"),
        Index("ix_site_feedback_status", "tenant_id", "status", "created_at"),
        Index("ix_site_feedback_kind", "tenant_id", "kind", "created_at"),
        Index("ix_site_feedback_duplicate", "tenant_id", "client_hash", "fingerprint", "created_at"),
    )


class SiteFeedbackReceipt(Base):
    """Durable anonymous idempotency receipts, without response bodies or raw IPs."""

    __tablename__ = "site_feedback_receipt"
    tenant_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    feedback_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "feedback_id"], ["site_feedback.tenant_id", "site_feedback.id"]),
    )


class StudentWork(Base, Identity):
    """A student's submitted work. Only rows a classroom teacher approved are shown on the public gallery."""

    __tablename__ = "student_work"
    published_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    classroom_id: Mapped[str] = mapped_column(String(36))
    student_member_id: Mapped[str] = mapped_column(String(36))
    subject: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(80))
    question: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(Text, default="")
    findings: Mapped[str] = mapped_column(Text, default="")
    file_kind: Mapped[str] = mapped_column(String(10))
    file_name: Mapped[str] = mapped_column(String(160))
    file_size: Mapped[int] = mapped_column(Integer)
    file_sha256: Mapped[str] = mapped_column(String(64))
    # Kept in the database so complete backups and transfers carry the work with its review.
    content: Mapped[str] = mapped_column(Text, deferred=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    reviewer_member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    review_highlight: Mapped[str] = mapped_column(Text, default="")
    review_improve: Mapped[str] = mapped_column(Text, default="")
    return_reason: Mapped[str] = mapped_column(Text, default="")
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        UniqueConstraint("tenant_id", "id"),
        ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
        ForeignKeyConstraint(["tenant_id", "student_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        ForeignKeyConstraint(["tenant_id", "reviewer_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        CheckConstraint("file_kind IN ('html','ipynb')"),
        CheckConstraint("status IN ('pending','approved','returned','withdrawn','hidden')"),
        CheckConstraint("revision >= 1"),
        Index("ix_student_work_status", "tenant_id", "status", "reviewed_at"),
        Index("ix_student_work_classroom", "tenant_id", "classroom_id", "status"),
        Index("ix_student_work_student", "tenant_id", "student_member_id", "submitted_at"),
    )

class StudentWorkVersion(Base, Identity):
    __tablename__ = 'student_work_version'
    work_id: Mapped[str] = mapped_column(ForeignKey('student_work.id'), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
    entry: Mapped[str] = mapped_column(String(512), default='')
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[datetime] = mapped_column(UTCDateTime)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    legacy_content: Mapped[str | None] = mapped_column(Text, nullable=True, deferred=True)
    __table_args__ = (UniqueConstraint('work_id','number'),)


class StudentWorkFile(Base, Identity):
    __tablename__ = 'student_work_file'
    version_id: Mapped[str] = mapped_column(ForeignKey('student_work_version.id'), index=True)
    path: Mapped[str] = mapped_column(String(512))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    mime: Mapped[str] = mapped_column(String(128))
    material: Mapped[bool] = mapped_column(Boolean, default=False)
    visibility: Mapped[str] = mapped_column(String(24), default='public')
    reason: Mapped[str] = mapped_column(String(600), default='')
    __table_args__ = (UniqueConstraint('version_id','path'),)


class StudentWorkReaction(Base, Identity):
    """Site-wide like and bookmark toggles on approved public works."""

    __tablename__ = "student_work_reaction"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    work_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(16))
    actor_key: Mapped[str] = mapped_column(String(80))
    member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "work_id"], ["student_work.tenant_id", "student_work.id"]),
        CheckConstraint("kind IN ('like','save')"),
        UniqueConstraint("tenant_id", "work_id", "kind", "actor_key", name="uq_work_reaction_actor"),
        Index("ix_work_reaction_work", "tenant_id", "work_id", "kind"),
    )


class StudentWorkComment(Base, Identity):
    """Site-wide persisted reader comments on approved public works."""

    __tablename__ = "student_work_comment"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    work_id: Mapped[str] = mapped_column(String(36))
    author_name: Mapped[str] = mapped_column(String(40))
    author_role: Mapped[str] = mapped_column(String(16), default="visitor")
    author_member_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    visitor_key: Mapped[str] = mapped_column(String(64), default="")
    client_hash: Mapped[str] = mapped_column(String(64), default="")
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="visible")
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "work_id"], ["student_work.tenant_id", "student_work.id"]),
        CheckConstraint("author_role IN ('visitor','student','teacher','admin')"),
        CheckConstraint("status IN ('visible','hidden')"),
        Index("ix_work_comment_work", "tenant_id", "work_id", "status", "created_at"),
    )


class PublishedAssessmentItem(Base, Identity):
    """Server-private, versioned single-choice question bank extracted at publication."""

    __tablename__ = "published_assessment_item"
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenant.id"))
    course_id: Mapped[str] = mapped_column(String(160))
    version: Mapped[str] = mapped_column(String(160))
    question_id: Mapped[str] = mapped_column(String(160))
    section_id: Mapped[str] = mapped_column(String(160))
    resource_index: Mapped[int] = mapped_column(Integer)
    question_index: Mapped[int] = mapped_column(Integer)
    knowledge_point: Mapped[str] = mapped_column(String(200))
    knowledge_point_source: Mapped[str] = mapped_column(String(24))
    question_type: Mapped[str] = mapped_column(String(32), default="single_choice")
    stem_summary: Mapped[str] = mapped_column(String(400), default="")
    options_json: Mapped[list] = mapped_column(JSON, default=list)
    correct_index: Mapped[int] = mapped_column(Integer)
    explanation: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (
        UniqueConstraint("tenant_id", "course_id", "version", "question_id"),
        ForeignKeyConstraint(["tenant_id", "course_id"],
                             ["published_course.tenant_id", "published_course.course_id"]),
        Index("ix_assessment_item_scope", "tenant_id", "course_id", "version", "section_id"),
    )


class AssessmentSubmission(Base, Identity):
    """One immutable server-graded answer attempt, isolated by release scene and version."""

    __tablename__ = "assessment_submission"
    tenant_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(160))
    scene: Mapped[str] = mapped_column(String(180))
    version: Mapped[str] = mapped_column(String(160))
    section_id: Mapped[str] = mapped_column(String(160))
    question_id: Mapped[str] = mapped_column(String(160))
    knowledge_point: Mapped[str] = mapped_column(String(200))
    attempt_no: Mapped[int] = mapped_column(Integer)
    selected_index: Mapped[int] = mapped_column(Integer)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    graded_by: Mapped[str] = mapped_column(String(32), default="server")
    client_event_id: Mapped[str] = mapped_column(String(128))
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "member_id"],
                             ["tenant_member.tenant_id", "tenant_member.id"]),
        ForeignKeyConstraint(["tenant_id", "course_id"],
                             ["published_course.tenant_id", "published_course.course_id"]),
        UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "client_event_id"),
        UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "question_id", "attempt_no"),
        CheckConstraint("attempt_no >= 1"),
        Index("ix_assessment_sub_scope", "tenant_id", "course_id", "scene", "version",
              "section_id", "question_id"),
    )


class ExperimentNotebookState(Base, Identity):
    """Per-student Jupyter experiment notebook working state, progress and quality summary."""

    __tablename__ = "experiment_notebook_state"
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    tenant_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(160))
    scene: Mapped[str] = mapped_column(String(180))
    version: Mapped[str] = mapped_column(String(160))
    experiment_id: Mapped[str] = mapped_column(String(80))
    chapter_no: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="started")
    cells_json: Mapped[list] = mapped_column(JSON, default=list)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0)
    completed_cells: Mapped[int] = mapped_column(Integer, default=0)
    required_cells: Mapped[int] = mapped_column(Integer, default=0)
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    success_run_count: Mapped[int] = mapped_column(Integer, default=0)
    error_run_count: Mapped[int] = mapped_column(Integer, default=0)
    checkpoint_results_json: Mapped[list] = mapped_column(JSON, default=list)
    passed_checkpoints: Mapped[int] = mapped_column(Integer, default=0)
    total_checkpoints: Mapped[int] = mapped_column(Integer, default=0)
    quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_tier: Mapped[str] = mapped_column(String(20), default="not_started")
    student_note: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    submission_count: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "member_id"],
                             ["tenant_member.tenant_id", "tenant_member.id"]),
        ForeignKeyConstraint(["tenant_id", "course_id"],
                             ["published_course.tenant_id", "published_course.course_id"]),
        UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version"),
        CheckConstraint("status IN ('started','in_progress','submitted')"),
        CheckConstraint("quality_tier IN ('not_started','needs_work','good','excellent')"),
        CheckConstraint("progress_percent >= 0 AND progress_percent <= 100"),
        Index("ix_experiment_state_scope", "tenant_id", "course_id", "scene", "version", "status"),
    )


class ExperimentSubmission(Base, Identity):
    """Immutable snapshot of a student's submitted Jupyter experiment notebook."""

    __tablename__ = "experiment_submission"
    tenant_id: Mapped[str] = mapped_column(String(36))
    member_id: Mapped[str] = mapped_column(String(36))
    course_id: Mapped[str] = mapped_column(String(160))
    scene: Mapped[str] = mapped_column(String(180))
    version: Mapped[str] = mapped_column(String(160))
    experiment_id: Mapped[str] = mapped_column(String(80))
    chapter_no: Mapped[int] = mapped_column(Integer, default=0)
    submission_no: Mapped[int] = mapped_column(Integer)
    cells_json: Mapped[list] = mapped_column(JSON, default=list)
    checkpoint_results_json: Mapped[list] = mapped_column(JSON, default=list)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0)
    passed_checkpoints: Mapped[int] = mapped_column(Integer, default=0)
    total_checkpoints: Mapped[int] = mapped_column(Integer, default=0)
    quality_score: Mapped[int] = mapped_column(Integer, default=0)
    quality_tier: Mapped[str] = mapped_column(String(20), default="needs_work")
    run_count: Mapped[int] = mapped_column(Integer, default=0)
    success_run_count: Mapped[int] = mapped_column(Integer, default=0)
    student_note: Mapped[str] = mapped_column(Text, default="")
    client_event_id: Mapped[str] = mapped_column(String(128))
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "member_id"],
                             ["tenant_member.tenant_id", "tenant_member.id"]),
        ForeignKeyConstraint(["tenant_id", "course_id"],
                             ["published_course.tenant_id", "published_course.course_id"]),
        UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "client_event_id"),
        UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "submission_no"),
        CheckConstraint("submission_no >= 1"),
        CheckConstraint("quality_tier IN ('needs_work','good','excellent')"),
        Index("ix_experiment_sub_scope", "tenant_id", "course_id", "scene", "version", "created_at"),
    )
