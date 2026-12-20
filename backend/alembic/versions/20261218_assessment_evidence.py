"""Add server-private assessment question bank and immutable answer attempts."""

from alembic import op
import sqlalchemy as sa

revision = "20261218_assessment_evidence"
down_revision = "20261203_work_social"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "published_assessment_item",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("question_id", sa.String(160), nullable=False),
        sa.Column("section_id", sa.String(160), nullable=False),
        sa.Column("resource_index", sa.Integer(), nullable=False),
        sa.Column("question_index", sa.Integer(), nullable=False),
        sa.Column("knowledge_point", sa.String(200), nullable=False),
        sa.Column("knowledge_point_source", sa.String(24), nullable=False),
        sa.Column("question_type", sa.String(32), nullable=False, server_default="single_choice"),
        sa.Column("stem_summary", sa.String(400), nullable=False, server_default=""),
        sa.Column("options_json", sa.JSON(), nullable=False),
        sa.Column("correct_index", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"],
                                ["published_course.tenant_id", "published_course.course_id"]),
        sa.UniqueConstraint("tenant_id", "course_id", "version", "question_id"),
    )
    op.create_index("ix_assessment_item_scope", "published_assessment_item",
                    ["tenant_id", "course_id", "version", "section_id"])

    op.create_table(
        "assessment_submission",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("section_id", sa.String(160), nullable=False),
        sa.Column("question_id", sa.String(160), nullable=False),
        sa.Column("knowledge_point", sa.String(200), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("selected_index", sa.Integer(), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("graded_by", sa.String(32), nullable=False, server_default="server"),
        sa.Column("client_event_id", sa.String(128), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"],
                                ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"],
                                ["published_course.tenant_id", "published_course.course_id"]),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "client_event_id"),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version",
                            "question_id", "attempt_no"),
        sa.CheckConstraint("attempt_no >= 1"),
    )
    op.create_index("ix_assessment_sub_scope", "assessment_submission",
                    ["tenant_id", "course_id", "scene", "version", "section_id", "question_id"])


def downgrade():
    op.drop_index("ix_assessment_sub_scope", table_name="assessment_submission")
    op.drop_table("assessment_submission")
    op.drop_index("ix_assessment_item_scope", table_name="published_assessment_item")
    op.drop_table("published_assessment_item")
