"""Store website feedback and anonymous submission receipts."""
from alembic import op
import sqlalchemy as sa

revision = "20261118_site_feedback"
down_revision = "20260929_discussion"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "site_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("language", sa.String(10), nullable=False),
        sa.Column("answers_json", sa.JSON(), nullable=False),
        sa.Column("client_hash", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("internal_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(36), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "updated_by"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.UniqueConstraint("tenant_id", "id"),
        sa.CheckConstraint("kind IN ('feedback','survey')"),
        sa.CheckConstraint("status IN ('new','in_progress','resolved','archived')"),
        sa.CheckConstraint("revision >= 1"),
    )
    op.create_index("ix_site_feedback_status", "site_feedback", ["tenant_id", "status", "created_at"])
    op.create_index("ix_site_feedback_kind", "site_feedback", ["tenant_id", "kind", "created_at"])
    op.create_index("ix_site_feedback_duplicate", "site_feedback", ["tenant_id", "client_hash", "fingerprint", "created_at"])
    op.create_table(
        "site_feedback_receipt",
        sa.Column("tenant_id", sa.String(36), primary_key=True),
        sa.Column("key_hash", sa.String(64), primary_key=True),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("feedback_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "feedback_id"], ["site_feedback.tenant_id", "site_feedback.id"]),
    )


def downgrade():
    op.drop_table("site_feedback_receipt")
    op.drop_index("ix_site_feedback_duplicate", table_name="site_feedback")
    op.drop_index("ix_site_feedback_kind", table_name="site_feedback")
    op.drop_index("ix_site_feedback_status", table_name="site_feedback")
    op.drop_table("site_feedback")
