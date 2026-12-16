"""Add cos_phi column to Telemetry

Revision ID: f621c49c7d39
Revises: dd625e44c329
Create Date: 2026-12-12 18:37:14.467774

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f621c49c7d39'
down_revision: Union[str, Sequence[str], None] = 'dd625e44c329'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'Telemetry',
        sa.Column('cos_phi', sa.DECIMAL(precision=3, scale=2), nullable=True),
        schema='dbo',
    )


def downgrade() -> None:
    op.drop_column('Telemetry', 'cos_phi', schema='dbo')
