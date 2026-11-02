"""Archive current releases and retain all subsequent publication snapshots."""
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "20260929_published_release"
down_revision = "20260929_learning_event"
branch_labels = None
depends_on = None


def upgrade():
    releases = op.create_table(
        "published_release",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("teacher_member_id", sa.String(36), nullable=False),
        sa.Column("lesson_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("restored_from", sa.String(160), nullable=True),
        sa.UniqueConstraint("tenant_id", "course_id", "version"),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"],
                                ["published_course.tenant_id", "published_course.course_id"]),
        sa.ForeignKeyConstraint(["tenant_id", "teacher_member_id"],
                                ["tenant_member.tenant_id", "tenant_member.id"]),
    )
    op.create_index("ix_published_release_history", "published_release",
                    ["tenant_id", "course_id", "created_at"])
    # Existing overwritten versions cannot be reconstructed. Preserve the current
    # snapshot honestly without inventing unavailable historical review evidence.
    courses = sa.table("published_course", *[
        sa.column(name, kind) for name, kind in (
            ("tenant_id", sa.String), ("course_id", sa.String), ("version", sa.String),
            ("teacher_member_id", sa.String), ("lesson_json", sa.JSON),
            ("updated_at", sa.DateTime(timezone=True)),
        )
    ])
    connection = op.get_bind()
    for row in connection.execute(sa.select(courses)).mappings():
        connection.execute(releases.insert().values(
            id=str(uuid4()), created_at=row["updated_at"], tenant_id=row["tenant_id"],
            course_id=row["course_id"], version=row["version"],
            teacher_member_id=row["teacher_member_id"], lesson_json=row["lesson_json"],
            evidence_json={"legacy": True}, restored_from=None,
        ))


def downgrade():
    op.drop_table("published_release")
