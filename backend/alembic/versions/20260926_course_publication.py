from alembic import op
import sqlalchemy as sa


revision = "20260926_course_publication"
down_revision = "20260921_phone_registration"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "published_course",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("teacher_member_id", sa.String(36), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("lesson_json", sa.JSON(), nullable=False),
        sa.Column("used_versions_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "course_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "teacher_member_id"],
            ["tenant_member.tenant_id", "tenant_member.id"],
        ),
        sa.CheckConstraint("status IN ('published','withdrawn')"),
    )
    op.create_table(
        "reading_progress",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("completed_json", sa.JSON(), nullable=False),
        sa.Column("resume", sa.String(160), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "course_id"],
            ["published_course.tenant_id", "published_course.course_id"],
        ),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version"),
    )


def downgrade():
    op.drop_table("reading_progress")
    op.drop_table("published_course")
