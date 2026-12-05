"""Add empty storage for student-visible academy publications."""
from alembic import op
import sqlalchemy as sa

revision = "20261127_academy"
down_revision = "20261128_student_work"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academy_library",
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), primary_key=True),
        sa.Column("scholars", sa.JSON(), nullable=False),
        sa.Column("works", sa.JSON(), nullable=False),
        sa.Column("graph", sa.JSON(), nullable=False),
    )
    op.create_table(
        "academy_course_graph",
        sa.Column("publication_id", sa.String(36), sa.ForeignKey("published_course.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("version", sa.String(160), primary_key=True),
        sa.Column("graph", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("academy_course_graph")
    op.drop_table("academy_library")
