"""Story-scoped cast and immutable generation snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0002_story_cast"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assets", sa.Column("storage_object_key", sa.Text(), nullable=True))
    op.add_column("generations", sa.Column("character_ids_json", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("generations", sa.Column("character_snapshot_json", sa.JSON(), nullable=False, server_default="{}"))
    op.create_table(
        "characters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=True),
        sa.Column("image_url", sa.Text(), nullable=False),
        sa.Column("source_generation_id", sa.String(36), sa.ForeignKey("generations.id"), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("deleted_at", sa.String(40), nullable=True),
    )
    op.create_index("ix_characters_project_id", "characters", ["project_id"])


def downgrade():
    op.drop_index("ix_characters_project_id", table_name="characters")
    op.drop_table("characters")
    op.drop_column("generations", "character_snapshot_json")
    op.drop_column("generations", "character_ids_json")
    op.drop_column("assets", "storage_object_key")
