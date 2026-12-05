"""Version student submissions; original single-file works are already stored in the database."""

from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone, timedelta
from uuid import uuid4
import secrets

revision = "20261130_work_bundle"
down_revision = "20261130_academy_resources"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "student_work", sa.Column("published_version_id", sa.String(36), nullable=True)
    )

    def identity():
        return [
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        ]

    v = op.create_table(
        "student_work_version",
        *identity(),
        sa.Column(
            "work_id", sa.String(36), sa.ForeignKey("student_work.id"), nullable=False
        ),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("entry", sa.String(512), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("legacy_content", sa.Text()),
        sa.UniqueConstraint("work_id", "number"),
    )
    op.create_index("ix_student_work_version_work_id", v.name, ["work_id"])
    f = op.create_table(
        "student_work_file",
        *identity(),
        sa.Column(
            "version_id",
            sa.String(36),
            sa.ForeignKey("student_work_version.id"),
            nullable=False,
        ),
        sa.Column("path", sa.String(512), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("mime", sa.String(128), nullable=False),
        sa.Column("material", sa.Boolean(), nullable=False),
        sa.Column("visibility", sa.String(24), nullable=False),
        sa.Column("reason", sa.String(600), nullable=False),
        sa.UniqueConstraint("version_id", "path"),
    )
    op.create_index("ix_student_work_file_version_id", f.name, ["version_id"])
    db = op.get_bind()
    w = sa.Table("student_work", sa.MetaData(), autoload_with=db)
    now = datetime.now(timezone.utc)
    for row in db.execute(sa.select(w)).mappings():
        vid = str(uuid4())
        meta = {
            k: row[k]
            for k in [
                "subject",
                "title",
                "question",
                "method",
                "findings",
                "review_highlight",
                "review_improve",
                "featured",
                "reviewer_member_id",
                "return_reason",
            ]
        }
        meta.update(
            legacy=True,
            submitted_at=str(row["submitted_at"]),
            reviewed_at=str(row["reviewed_at"] or ""),
        )
        db.execute(
            v.insert().values(
                id=vid,
                created_at=now,
                work_id=row["id"],
                number=1,
                status=row["status"],
                entry=row["file_name"],
                snapshot=meta,
                report={},
                token=secrets.token_urlsafe(32),
                expires=now + timedelta(days=7),
                paused=False,
                legacy_content=row["content"],
            )
        )
        db.execute(
            f.insert().values(
                id=str(uuid4()),
                created_at=now,
                version_id=vid,
                path=row["file_name"],
                size=row["file_size"],
                sha256=row["file_sha256"],
                mime="text/html"
                if row["file_kind"] == "html"
                else "application/x-ipynb+json",
                material=False,
                visibility="public",
                reason="",
            )
        )
        if row["status"] == "approved":
            db.execute(
                w.update().where(w.c.id == row["id"]).values(published_version_id=vid)
            )


def downgrade():
    raise RuntimeError(
        "Restore the matching database and file backup; downgrading would discard reviewed versions."
    )
