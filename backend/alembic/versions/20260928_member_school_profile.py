from alembic import op
import sqlalchemy as sa


revision = "20260928_member_school_profile"
down_revision = "20260926_course_publication"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenant_member", sa.Column("school_name", sa.String(200), nullable=True))


def downgrade():
    op.drop_column("tenant_member", "school_name")
