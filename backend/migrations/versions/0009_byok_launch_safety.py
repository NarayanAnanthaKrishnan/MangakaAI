"""Normalize historical funding and persist credential request admission."""
from alembic import op
import sqlalchemy as sa
revision = "0009_byok_launch_safety"
down_revision = "0008_trial_verification_attempts"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("assets", "generations"):
        op.execute(sa.text(f"UPDATE {table} SET funding_source = CASE WHEN credential_id IS NULL THEN 'server' ELSE 'byok' END WHERE funding_source IS NULL"))
    op.create_table("credential_request_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner", sa.String(36), nullable=False),
        sa.Column("ip_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False))
    for field in ("owner", "ip_hash", "created_at"):
        op.create_index("ix_credential_request_events_" + field, "credential_request_events", [field])


def downgrade():
    op.drop_table("credential_request_events")
    # Funding classifications remain valid when rolling back the table addition.
