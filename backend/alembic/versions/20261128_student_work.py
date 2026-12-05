"""Store student works submitted for teacher review and the public gallery."""
from alembic import op
import sqlalchemy as sa

revision = "20261128_student_work"
down_revision = "20261118_site_feedback"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_work",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("classroom_id", sa.String(36), nullable=False),
        sa.Column("student_member_id", sa.String(36), nullable=False),
        sa.Column("subject", sa.String(40), nullable=False),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("question", sa.Text(), nullable=False, server_default=""),
        sa.Column("method", sa.Text(), nullable=False, server_default=""),
        sa.Column("findings", sa.Text(), nullable=False, server_default=""),
        sa.Column("file_kind", sa.String(10), nullable=False),
        sa.Column("file_name", sa.String(160), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewer_member_id", sa.String(36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_highlight", sa.Text(), nullable=False, server_default=""),
        sa.Column("review_improve", sa.Text(), nullable=False, server_default=""),
        sa.Column("return_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("featured", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "student_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "reviewer_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("file_kind IN ('html','ipynb')"),
        sa.CheckConstraint("status IN ('pending','approved','returned','withdrawn','hidden')"),
        sa.CheckConstraint("revision >= 1"),
    )
    op.create_index("ix_student_work_status", "student_work", ["tenant_id", "status", "reviewed_at"])
    op.create_index("ix_student_work_classroom", "student_work", ["tenant_id", "classroom_id", "status"])
    op.create_index("ix_student_work_student", "student_work", ["tenant_id", "student_member_id", "submitted_at"])


def downgrade():
    op.drop_index("ix_student_work_student", table_name="student_work")
    op.drop_index("ix_student_work_classroom", table_name="student_work")
    op.drop_index("ix_student_work_status", table_name="student_work")
    op.drop_table("student_work")
