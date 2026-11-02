from alembic import op
import sqlalchemy as sa


revision = "20260928_learning_attempt"
down_revision = "20260928_member_school_profile"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_attempt",
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("questions_json", sa.JSON(), nullable=False),
        sa.Column("thinking_json", sa.JSON(), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=False),
        sa.Column("thoughts_json", sa.JSON(), nullable=False),
        sa.Column("marked_json", sa.JSON(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"], ["published_course.tenant_id", "published_course.course_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version"),
        sa.CheckConstraint("status IN ('draft','submitted')"),
        sa.CheckConstraint("revision >= 1"),
    )


def downgrade():
    op.drop_table("learning_attempt")
