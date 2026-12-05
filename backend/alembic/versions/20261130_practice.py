"""Scholar sessions, server-side mastery marks and the practice field (实践场)."""
import sqlalchemy as sa
from alembic import op


revision = "20261130_practice"
down_revision = "20261129_academy_draft"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academy_session",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("tenant_member.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scholar", sa.String(80), nullable=False),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("messages", sa.JSON(), nullable=False),
        sa.Column("board", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("member_id", "scholar", "mode"),
    )
    op.create_table(
        "academy_mark",
        sa.Column("member_id", sa.String(36), sa.ForeignKey("tenant_member.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("scope", sa.String(240), primary_key=True),
        sa.Column("concept", sa.String(160), primary_key=True),
        sa.Column("state", sa.String(20), nullable=True),
        sa.Column("practiced", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "practice_assignment",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("classroom_id", sa.String(36), nullable=False, index=True),
        sa.Column("teacher_member_id", sa.String(36), nullable=False),
        sa.Column("package", sa.String(80), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.CheckConstraint("status IN ('active','closed')"),
    )
    op.create_table(
        "practice_attempt",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("tenant_member.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("package", sa.String(80), nullable=False),
        sa.Column("assignment_id", sa.String(36), nullable=True, index=True),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("scene", sa.String(80), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("ending", sa.String(80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active','finished','abandoned')"),
    )


def downgrade():
    op.drop_table("practice_attempt")
    op.drop_table("practice_assignment")
    op.drop_table("academy_mark")
    op.drop_table("academy_session")
