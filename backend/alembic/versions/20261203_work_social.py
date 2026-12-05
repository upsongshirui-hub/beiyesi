"""Add site-wide reactions and comments for approved public student works."""

from alembic import op
import sqlalchemy as sa

revision = "20261203_work_social"
down_revision = "20261201_merge_bookshelf_work"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_work_reaction",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("work_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("actor_key", sa.String(80), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id", "work_id"], ["student_work.tenant_id", "student_work.id"]),
        sa.CheckConstraint("kind IN ('like','save')"),
        sa.UniqueConstraint("tenant_id", "work_id", "kind", "actor_key", name="uq_work_reaction_actor"),
    )
    op.create_index("ix_work_reaction_work", "student_work_reaction", ["tenant_id", "work_id", "kind"])

    op.create_table(
        "student_work_comment",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("work_id", sa.String(36), nullable=False),
        sa.Column("author_name", sa.String(40), nullable=False),
        sa.Column("author_role", sa.String(16), nullable=False, server_default="visitor"),
        sa.Column("author_member_id", sa.String(36), nullable=True),
        sa.Column("visitor_key", sa.String(64), nullable=False, server_default=""),
        sa.Column("client_hash", sa.String(64), nullable=False, server_default=""),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="visible"),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id", "work_id"], ["student_work.tenant_id", "student_work.id"]),
        sa.CheckConstraint("author_role IN ('visitor','student','teacher','admin')"),
        sa.CheckConstraint("status IN ('visible','hidden')"),
    )
    op.create_index("ix_work_comment_work", "student_work_comment", ["tenant_id", "work_id", "status", "created_at"])


def downgrade():
    op.drop_index("ix_work_comment_work", table_name="student_work_comment")
    op.drop_table("student_work_comment")
    op.drop_index("ix_work_reaction_work", table_name="student_work_reaction")
    op.drop_table("student_work_reaction")
