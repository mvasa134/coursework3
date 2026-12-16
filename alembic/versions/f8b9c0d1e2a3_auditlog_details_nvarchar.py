"""AuditLog.details: VARCHAR(MAX) → NVARCHAR(MAX) (кирилиця в журналі аудиту)

Revision ID: f8b9c0d1e2a3
Revises: e7a1b2c3d4f5
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op

revision: str = "f8b9c0d1e2a3"
down_revision: Union[str, Sequence[str], None] = "e7a1b2c3d4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE dbo.AuditLog ALTER COLUMN details NVARCHAR(MAX) NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE dbo.AuditLog ALTER COLUMN details VARCHAR(MAX) NULL")
