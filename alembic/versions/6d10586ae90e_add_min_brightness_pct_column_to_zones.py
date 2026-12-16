"""add min_brightness_pct column to zones

Revision ID: 6d10586ae90e
Revises: f621c49c7d39
Create Date: 2026-12-12 18:53:29.257523

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '6d10586ae90e'
down_revision: Union[str, Sequence[str], None] = 'f621c49c7d39'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'Zones',
        sa.Column('min_brightness_pct', sa.SmallInteger(), nullable=False, server_default='10'),
        schema='dbo',
    )


def downgrade() -> None:
    op.drop_column('Zones', 'min_brightness_pct', schema='dbo')
