"""Persist private course graph contributions."""
from alembic import op
import sqlalchemy as sa

revision = "20261128_academy_points"
down_revision = "20261127_academy"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academy_student_point",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("publication_id", sa.String(36), sa.ForeignKey("published_course.id", ondelete="CASCADE"), nullable=False),
        sa.Column("member_id", sa.String(36), sa.ForeignKey("tenant_member.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(36), nullable=False),
        sa.Column("explanation", sa.String(1500), nullable=False),
        sa.Column("formula", sa.String(400), nullable=False),
        sa.Column("anchor", sa.String(160)),
        sa.UniqueConstraint("publication_id", "member_id", "name"),
    )
    op.create_index("ix_academy_student_point_publication_id", "academy_student_point", ["publication_id"])


def downgrade():
    op.drop_table("academy_student_point")
