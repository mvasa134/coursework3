"""Zones.autonomous_mode / safe_brightness_pct (були в моделі, але не в міграціях) та Luminaires.phase

Revision ID: c4e1a7f09b32
Revises: 6d10586ae90e
Create Date: 2026-12-13

Міграція ідемпотентна (IF COL_LENGTH ... IS NULL): безпечна і для БД, де ці колонки
вже додавали вручну чи через create_all.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "c4e1a7f09b32"
down_revision: Union[str, Sequence[str], None] = "6d10586ae90e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    IF COL_LENGTH('dbo.Zones', 'autonomous_mode') IS NULL
        ALTER TABLE dbo.Zones ADD autonomous_mode BIT NOT NULL
            CONSTRAINT DF_Zones_autonomous_mode DEFAULT 0
    """)
    op.execute("""
    IF COL_LENGTH('dbo.Zones', 'safe_brightness_pct') IS NULL
        ALTER TABLE dbo.Zones ADD safe_brightness_pct SMALLINT NOT NULL
            CONSTRAINT DF_Zones_safe_brightness_pct DEFAULT 100
            CONSTRAINT CK_Zones_safe_brightness_pct CHECK (safe_brightness_pct BETWEEN 0 AND 100)
    """)
    op.execute("""
    IF COL_LENGTH('dbo.Luminaires', 'phase') IS NULL
        ALTER TABLE dbo.Luminaires ADD phase TINYINT NOT NULL
            CONSTRAINT DF_Luminaires_phase DEFAULT 1
            CONSTRAINT CK_Luminaires_phase CHECK (phase BETWEEN 1 AND 3)
    """)


def downgrade() -> None:
    op.execute("""
    IF COL_LENGTH('dbo.Luminaires', 'phase') IS NOT NULL
    BEGIN
        ALTER TABLE dbo.Luminaires DROP CONSTRAINT IF EXISTS CK_Luminaires_phase;
        ALTER TABLE dbo.Luminaires DROP CONSTRAINT IF EXISTS DF_Luminaires_phase;
        ALTER TABLE dbo.Luminaires DROP COLUMN phase;
    END
    """)
    op.execute("""
    IF COL_LENGTH('dbo.Zones', 'safe_brightness_pct') IS NOT NULL
    BEGIN
        ALTER TABLE dbo.Zones DROP CONSTRAINT IF EXISTS CK_Zones_safe_brightness_pct;
        ALTER TABLE dbo.Zones DROP CONSTRAINT IF EXISTS DF_Zones_safe_brightness_pct;
        ALTER TABLE dbo.Zones DROP COLUMN safe_brightness_pct;
    END
    """)
    op.execute("""
    IF COL_LENGTH('dbo.Zones', 'autonomous_mode') IS NOT NULL
    BEGIN
        ALTER TABLE dbo.Zones DROP CONSTRAINT IF EXISTS DF_Zones_autonomous_mode;
        ALTER TABLE dbo.Zones DROP COLUMN autonomous_mode;
    END
    """)
