"""Sponsored generation funding and durable trial claims."""
from alembic import op
import sqlalchemy as sa
revision = '0007_sponsored_trial'
down_revision = '0006_byok_credentials'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('assets', sa.Column('funding_source', sa.String(16), nullable=True))
    op.add_column('generations', sa.Column('funding_source', sa.String(16), nullable=True))
    op.add_column('generations', sa.Column('trial_reserve', sa.Float(), nullable=False, server_default='0'))
    op.add_column('generations', sa.Column('trial_settled', sa.Integer(), nullable=False, server_default='0'))
    op.create_table('trial_claims', sa.Column('owner', sa.String(36), primary_key=True), sa.Column('ip_hash', sa.String(64), nullable=False), sa.Column('created_at', sa.String(40), nullable=False))
    op.create_index('ix_trial_claims_ip_hash', 'trial_claims', ['ip_hash'])

def downgrade():
    op.drop_table('trial_claims')
    op.drop_column('generations', 'trial_settled')
    op.drop_column('generations', 'trial_reserve')
    op.drop_column('generations', 'funding_source')
    op.drop_column('assets', 'funding_source')
