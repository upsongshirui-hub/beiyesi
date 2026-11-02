"""Add release scoped course discussions."""
from alembic import op
import sqlalchemy as sa

revision = "20260929_discussion"
down_revision = "20260929_published_release"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "discussion_topic",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("author_member_id", sa.String(36), nullable=False),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("block_id", sa.String(160), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("reply_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"], ["published_course.tenant_id", "published_course.course_id"]),
        sa.ForeignKeyConstraint(["tenant_id", "author_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("status IN ('open','closed','deleted')"),
    )
    op.create_index("ix_discussion_topic_scope", "discussion_topic",
                    ["tenant_id", "course_id", "scene", "version", "created_at"])
    op.create_table(
        "discussion_reply",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("topic_id", sa.String(36), nullable=False),
        sa.Column("author_member_id", sa.String(36), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="visible"),
        sa.ForeignKeyConstraint(["tenant_id", "topic_id"], ["discussion_topic.tenant_id", "discussion_topic.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "author_member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("status IN ('visible','deleted')"),
    )
    op.create_index("ix_discussion_reply_topic", "discussion_reply",
                    ["tenant_id", "topic_id", "created_at"])


def downgrade():
    op.drop_table("discussion_reply")
    op.drop_index("ix_discussion_topic_scope", table_name="discussion_topic")
    op.drop_table("discussion_topic")
