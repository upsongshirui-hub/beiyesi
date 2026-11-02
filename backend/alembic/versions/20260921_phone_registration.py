"""Phone registration; preserve existing usernames, accounts, and enrollments."""
from alembic import op
import sqlalchemy as sa


revision = "20260921_phone_registration"
down_revision = "124a44d63d92"
branch_labels = None
depends_on = None


def _student_number_check(required):
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        # SQLite cannot DROP CHECK. Supply the complete reflected table so its
        # existing unique keys, role check, and FKs survive the batch rebuild.
        table = sa.Table("tenant_member", sa.MetaData(), autoload_with=connection)
        for constraint in list(table.constraints):
            if isinstance(constraint, sa.CheckConstraint) and "student_number" in str(constraint.sqltext):
                table.constraints.remove(constraint)
        if required:
            table.append_constraint(sa.CheckConstraint(
                "role != 'student' OR student_number IS NOT NULL",
                name="ck_member_student_number_required"))
        with op.batch_alter_table("tenant_member", recreate="always", copy_from=table):
            pass
    else:
        for constraint in sa.inspect(connection).get_check_constraints("tenant_member"):
            if "student_number" in constraint["sqltext"]:
                op.drop_constraint(constraint["name"], "tenant_member", type_="check")
        if required:
            op.create_check_constraint("ck_member_student_number_required", "tenant_member",
                                       "role != 'student' OR student_number IS NOT NULL")


def upgrade():
    op.add_column("user_account", sa.Column("phone", sa.String(20), nullable=True))
    op.create_index("uq_user_account_phone", "user_account", ["tenant_id", "phone"], unique=True)
    _student_number_check(required=False)
    op.create_table("registration_challenge",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("role IN ('teacher','student')"))
    op.create_index("ix_registration_challenge_phone", "registration_challenge", ["tenant_id", "phone"])


def downgrade():
    count = op.get_bind().scalar(sa.text(
        "SELECT COUNT(*) FROM tenant_member WHERE role = 'student' AND student_number IS NULL"))
    if count:
        raise RuntimeError("Cannot downgrade while self-registered students have no student number; preserve or migrate those accounts first")
    op.drop_table("registration_challenge")
    _student_number_check(required=True)
    op.drop_index("uq_user_account_phone", table_name="user_account")
    op.drop_column("user_account", "phone")
