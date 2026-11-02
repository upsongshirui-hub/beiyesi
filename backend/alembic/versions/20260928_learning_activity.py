"""Persist published-course experiments, video playback and grounded tutoring."""
from alembic import op
import sqlalchemy as sa

revision = "20260928_learning_activity"
down_revision = "20260928_learning_attempt"
branch_labels = None
depends_on = None


def scope_columns():
    return [sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("tenant_id", sa.String(36), nullable=False),
            sa.Column("member_id", sa.String(36), nullable=False),
            sa.Column("course_id", sa.String(160), nullable=False),
            sa.Column("scene", sa.String(180), nullable=False),
            sa.Column("version", sa.String(160), nullable=False),
            sa.ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
            sa.ForeignKeyConstraint(["tenant_id", "course_id"], ["published_course.tenant_id", "published_course.course_id"])]


def upgrade():
    op.create_table("experiment_snapshot", *scope_columns(),
        sa.Column("resource_id", sa.String(160), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("template_id", sa.String(80), nullable=False),
        sa.Column("parameters_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False))
    op.create_index("ix_snapshot_scope", "experiment_snapshot", ["tenant_id", "member_id", "course_id", "scene", "version"])
    op.create_table("video_progress", *scope_columns(),
        sa.Column("resource_id", sa.String(160), nullable=False),
        sa.Column("position_ms", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("watched_json", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "resource_id"))
    op.create_table("tutor_exchange", *scope_columns(),
        sa.Column("request_record_id", sa.String(36), nullable=False, unique=True),
        sa.Column("current_block", sa.String(160), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("events_json", sa.JSON(), nullable=False),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("experiment_snapshot.id"), nullable=True))
    op.create_index("ix_tutor_scope", "tutor_exchange", ["tenant_id", "member_id", "course_id", "scene", "version"])


def downgrade():
    op.drop_table("tutor_exchange")
    op.drop_table("video_progress")
    op.drop_table("experiment_snapshot")
