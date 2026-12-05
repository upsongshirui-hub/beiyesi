"""Academy uploads, classroom resources and personal bookshelves."""
import sqlalchemy as sa
from alembic import op

revision = "20261130_academy_resources"
down_revision = "20261130_practice"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "academy_asset",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenant.id"), nullable=False),
        sa.Column("member_id", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "member_id"], ["tenant_member.tenant_id", "tenant_member.id"]),
        sa.UniqueConstraint("member_id", "kind", "digest"),
        sa.CheckConstraint("kind IN ('pdf','portrait')"),
    )
    op.create_table(
        "academy_class_resource",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=False),
        sa.Column("classroom_id", sa.String(36), nullable=False),
        sa.Column("catalog_work_id", sa.String(80)),
        sa.Column("pdf_asset_id", sa.String(36), sa.ForeignKey("academy_asset.id")),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("author", sa.String(200), nullable=False),
        sa.Column("scholar", sa.String(80)),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id", "classroom_id"], ["classroom.tenant_id", "classroom.id"]),
        sa.CheckConstraint("catalog_work_id IS NULL OR pdf_asset_id IS NULL"),
    )
    op.create_index("ix_academy_class_resource_classroom_id", "academy_class_resource", ["classroom_id"])
    op.create_index("ix_academy_class_resource_pdf_asset_id", "academy_class_resource", ["pdf_asset_id"])
    op.create_table(
        "academy_shelf",
        sa.Column("member_id", sa.String(36), sa.ForeignKey("tenant_member.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("categories", sa.JSON(), nullable=False),
        sa.Column("books", sa.JSON(), nullable=False),
    )
    constraints = sa.inspect(op.get_bind()).get_unique_constraints("academy_session")
    old_name = next(item["name"] for item in constraints if item["column_names"] == ["member_id", "scholar", "mode"])
    convention = {"uq": "uq_%(table_name)s_%(column_0_name)s"}
    with op.batch_alter_table("academy_session", naming_convention=convention) as batch:
        batch.add_column(sa.Column("context", sa.String(36), nullable=False, server_default=""))
        batch.drop_constraint(old_name or "uq_academy_session_member_id", type_="unique")
        batch.create_unique_constraint("uq_academy_session_context", ["member_id", "scholar", "mode", "context"])


def downgrade():
    sessions = sa.table("academy_session", sa.column("context", sa.String()))
    op.execute(sessions.delete().where(sessions.c.context != ""))
    with op.batch_alter_table("academy_session") as batch:
        batch.drop_constraint("uq_academy_session_context", type_="unique")
        batch.drop_column("context")
        batch.create_unique_constraint("uq_academy_session_member_id", ["member_id", "scholar", "mode"])
    op.drop_table("academy_shelf")
    op.drop_table("academy_class_resource")
    op.drop_table("academy_asset")
