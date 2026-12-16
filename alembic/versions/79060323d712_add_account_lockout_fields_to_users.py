"""Add account lockout fields to Users

Revision ID: 79060323d712
Revises: 001
Create Date: 2026-12-12 18:27:02.054814

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '79060323d712'
down_revision: Union[str, Sequence[str], None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('Users', sa.Column('failed_login_attempts', sa.Integer(), nullable=False, server_default='0'), schema='dbo')
    op.add_column('Users', sa.Column('lockout_until', sa.DateTime(), nullable=True), schema='dbo')


def downgrade() -> None:
    op.drop_column('Users', 'lockout_until', schema='dbo')
    op.drop_column('Users', 'failed_login_attempts', schema='dbo')
