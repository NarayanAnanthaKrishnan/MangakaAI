"""Persist successful image verification."""
from alembic import op
import sqlalchemy as sa

revision = "0003_verified_uploads"
down_revision = "0002_story_cast"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("assets", sa.Column("verified_at", sa.String(40), nullable=True))


def downgrade():
    op.drop_column("assets", "verified_at")
