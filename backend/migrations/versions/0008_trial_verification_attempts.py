"""Throttle challenge attempts independently of paid admission."""
from alembic import op
import sqlalchemy as sa
revision = '0008_trial_verification_attempts'
down_revision = '0007_sponsored_trial'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('trial_verification_attempts', sa.Column('id', sa.String(36), primary_key=True), sa.Column('owner', sa.String(36), nullable=False), sa.Column('ip_hash', sa.String(64), nullable=False), sa.Column('created_at', sa.String(40), nullable=False))
    for field in ('owner', 'ip_hash', 'created_at'):
        op.create_index('ix_trial_verification_attempts_' + field, 'trial_verification_attempts', [field])

def downgrade():
    op.drop_table('trial_verification_attempts')
