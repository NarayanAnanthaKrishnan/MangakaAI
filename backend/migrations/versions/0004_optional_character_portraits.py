"""Allow story characters defined solely by a written description."""
from alembic import op
import sqlalchemy as sa

revision = "0004_optional_portraits"
down_revision = "0003_verified_uploads"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("characters") as batch:
        batch.alter_column("image_url", existing_type=sa.Text(), nullable=True)


def downgrade():
    # Downgrading requires resolving any description-only rows first.
    with op.batch_alter_table("characters") as batch:
        batch.alter_column("image_url", existing_type=sa.Text(), nullable=False)
