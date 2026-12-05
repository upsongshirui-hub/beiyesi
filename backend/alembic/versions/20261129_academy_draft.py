"""Store the unpublished academy catalog per tenant."""
import sqlalchemy as sa
from alembic import op

revision = "20261129_academy_draft"
down_revision = "20261128_academy_points"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academy_library_draft",
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), primary_key=True),
        sa.Column("content", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("academy_library_draft")
