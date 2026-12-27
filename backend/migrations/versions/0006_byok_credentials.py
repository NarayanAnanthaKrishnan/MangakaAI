"""Bind BYOK jobs to a non-reversible credential identifier."""
from alembic import op
import sqlalchemy as sa
revision = '0006_byok_credentials'
down_revision = '0005_upload_sign_events'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('assets', sa.Column('credential_id', sa.String(64), nullable=True))
    op.add_column('generations', sa.Column('credential_id', sa.String(64), nullable=True))

def downgrade():
    op.drop_column('assets', 'credential_id')
    op.drop_column('generations', 'credential_id')
