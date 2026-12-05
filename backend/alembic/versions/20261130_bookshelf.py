"""Personal book records, teacher reading links, and recommendations."""
import sqlalchemy as sa
from alembic import op

revision = "20261130_bookshelf"
down_revision = "20261130_academy_resources"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("academy_shelf", sa.Column("personal_books", sa.JSON(), server_default="[]", nullable=False))
    op.add_column("academy_class_resource", sa.Column("book_url", sa.Text()))
    op.create_table(
        "academy_book_recommendation",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("book_id", sa.String(36), nullable=False),
        sa.Column("book", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("work_id", sa.String(80)),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("member_id", "book_id"),
    )
    op.create_index("ix_academy_book_recommendation_tenant_id", "academy_book_recommendation", ["tenant_id"])


def downgrade():
    op.drop_table("academy_book_recommendation")
    op.drop_column("academy_class_resource", "book_url")
    op.drop_column("academy_shelf", "personal_books")
