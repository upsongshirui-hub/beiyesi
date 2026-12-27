"""Add Jupyter experiment notebook states and immutable submissions."""

from alembic import op
import sqlalchemy as sa

revision = "20261223_experiment_lab"
down_revision = "20261218_assessment_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "experiment_notebook_state",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("experiment_id", sa.String(80), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="started"),
        sa.Column("cells_json", sa.JSON(), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_cells", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("required_cells", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success_run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("checkpoint_results_json", sa.JSON(), nullable=False),
        sa.Column("passed_checkpoints", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_checkpoints", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quality_score", sa.Integer(), nullable=True),
        sa.Column("quality_tier", sa.String(20), nullable=False, server_default="not_started"),
        sa.Column("student_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submission_count", sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"],
                                ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"],
                                ["published_course.tenant_id", "published_course.course_id"]),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version"),
        sa.CheckConstraint("status IN ('started','in_progress','submitted')"),
        sa.CheckConstraint("quality_tier IN ('not_started','needs_work','good','excellent')"),
        sa.CheckConstraint("progress_percent >= 0 AND progress_percent <= 100"),
    )
    op.create_index("ix_experiment_state_scope", "experiment_notebook_state",
                    ["tenant_id", "course_id", "scene", "version", "status"])

    op.create_table(
        "experiment_submission",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("course_id", sa.String(160), nullable=False),
        sa.Column("scene", sa.String(180), nullable=False),
        sa.Column("version", sa.String(160), nullable=False),
        sa.Column("experiment_id", sa.String(80), nullable=False),
        sa.Column("chapter_no", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("submission_no", sa.Integer(), nullable=False),
        sa.Column("cells_json", sa.JSON(), nullable=False),
        sa.Column("checkpoint_results_json", sa.JSON(), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("passed_checkpoints", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_checkpoints", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quality_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quality_tier", sa.String(20), nullable=False, server_default="needs_work"),
        sa.Column("run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success_run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("student_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("client_event_id", sa.String(128), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"],
                                ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.ForeignKeyConstraint(["tenant_id", "course_id"],
                                ["published_course.tenant_id", "published_course.course_id"]),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "client_event_id"),
        sa.UniqueConstraint("tenant_id", "member_id", "course_id", "scene", "version", "submission_no"),
        sa.CheckConstraint("submission_no >= 1"),
        sa.CheckConstraint("quality_tier IN ('needs_work','good','excellent')"),
    )
    op.create_index("ix_experiment_sub_scope", "experiment_submission",
                    ["tenant_id", "course_id", "scene", "version", "created_at"])


def downgrade():
    op.drop_index("ix_experiment_sub_scope", table_name="experiment_submission")
    op.drop_table("experiment_submission")
    op.drop_index("ix_experiment_state_scope", table_name="experiment_notebook_state")
    op.drop_table("experiment_notebook_state")
