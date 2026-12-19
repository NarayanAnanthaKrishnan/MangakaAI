"""Add durable upload signing admission events."""
from alembic import op
import sqlalchemy as sa

revision = "0005_upload_sign_events"
down_revision = "0004_optional_portraits"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("upload_sign_events",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("session_id", sa.String(36), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_upload_sign_events_created_at", "upload_sign_events", ["created_at"])
    op.create_index("ix_upload_sign_events_session_created", "upload_sign_events", ["session_id", "created_at"])


def downgrade():
    op.drop_index("ix_upload_sign_events_session_created", table_name="upload_sign_events")
    op.drop_index("ix_upload_sign_events_created_at", table_name="upload_sign_events")
    op.drop_table("upload_sign_events")
