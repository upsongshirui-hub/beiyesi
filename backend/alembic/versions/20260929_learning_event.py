"""Add immutable, version-scoped student learning events."""
from alembic import op
import sqlalchemy as sa


revision = "20260929_learning_event"
down_revision = "20260928_learning_activity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "learning_event",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("client_event_id", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(48), nullable=False),
        sa.Column("block_id", sa.String(160), nullable=True),
        sa.Column("resource_id", sa.String(160), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"], ["published_course.tenant_id", "published_course.course_id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "client_event_id"),
    )
    op.create_index("ix_learning_event_scope", "learning_event",
                    ["tenant_id", "course_id", "scene", "version", "occurred_at"])


def downgrade():
    op.drop_table("learning_event")
