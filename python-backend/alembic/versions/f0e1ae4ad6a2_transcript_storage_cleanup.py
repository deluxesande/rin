"""Durable storage cleanup for deleted transcripts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f0e1ae4ad6a2"
down_revision = "caac0d197826"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "transcript_storage_cleanup",
        sa.Column("transcript_id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("upload_keys", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_transcript_storage_cleanup_ready_at", "transcript_storage_cleanup", ["ready_at"])


def downgrade() -> None:
    op.drop_table("transcript_storage_cleanup")
