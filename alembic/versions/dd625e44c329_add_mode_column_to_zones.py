"""Add mode column to Zones

Revision ID: dd625e44c329
Revises: 79060323d712
Create Date: 2026-12-12 18:35:19.260545

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'dd625e44c329'
down_revision: Union[str, Sequence[str], None] = '79060323d712'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('Zones', sa.Column('mode', sa.String(length=20), nullable=False, server_default='normal'), schema='dbo')


def downgrade() -> None:
    op.drop_column('Zones', 'mode', schema='dbo')
