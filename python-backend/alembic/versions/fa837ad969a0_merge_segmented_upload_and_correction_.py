"""merge segmented upload and correction dictionary

Revision ID: fa837ad969a0
Revises: 00c25932e7cb, 0812f46ae793
Create Date: 2026-12-02 05:27:44.790307

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'fa837ad969a0'
down_revision: Union[str, Sequence[str], None] = ('00c25932e7cb', '0812f46ae793')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
