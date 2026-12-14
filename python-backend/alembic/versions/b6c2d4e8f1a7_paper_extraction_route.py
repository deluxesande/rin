"""paper extraction route and marks check

Revision ID: b6c2d4e8f1a7
Revises: 8d3b7f0a1c44
"""

import sqlalchemy as sa
from alembic import op

revision = "b6c2d4e8f1a7"
down_revision = "8d3b7f0a1c44"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("detected_route", "extraction_route", "marks_check"):
        op.add_column("papers", sa.Column(name, sa.Text(), nullable=True))


def downgrade() -> None:
    for name in ("marks_check", "extraction_route", "detected_route"):
        op.drop_column("papers", name)
