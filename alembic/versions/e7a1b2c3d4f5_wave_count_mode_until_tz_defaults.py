"""DimmingScenarios.wave_luminaires_count, Zones.mode_until, пороги та режими за ТЗ

* FR-1.1: кількість світильників N (1–10), які вмикає «світлова хвиля».
* Табл. 3: строкові режими зони (святковий / комендантська година) — Zones.mode_until.
* Табл. 2: допустимий діапазон напруги 207–253 В (у початкових даних помилково було 180–250).
* Табл. 3: сценарії «Стандартний» та «Нічний економний» як готові шаблони.

Revision ID: e7a1b2c3d4f5
Revises: c4e1a7f09b32
Create Date: 2026-12-14
"""
from typing import Sequence, Union

from alembic import op

revision: str = "e7a1b2c3d4f5"
down_revision: Union[str, Sequence[str], None] = "c4e1a7f09b32"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    IF COL_LENGTH('dbo.DimmingScenarios', 'wave_luminaires_count') IS NULL
    BEGIN
        ALTER TABLE dbo.DimmingScenarios ADD wave_luminaires_count SMALLINT NOT NULL
            CONSTRAINT DF_Scenarios_wave_count DEFAULT 3;
    END
    """)
    op.execute("""
    IF NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = 'CK_Scenarios_wave_count')
        ALTER TABLE dbo.DimmingScenarios ADD CONSTRAINT CK_Scenarios_wave_count
            CHECK (wave_luminaires_count BETWEEN 1 AND 10);
    """)
    op.execute("""
    IF COL_LENGTH('dbo.Zones', 'mode_until') IS NULL
        ALTER TABLE dbo.Zones ADD mode_until DATETIME NULL;
    """)
    op.execute("""
    UPDATE dbo.Thresholds SET min_value = 207, max_value = 253
    WHERE parameter_name = N'voltage' AND min_value = 180 AND max_value = 250;
    """)
    op.execute("""
    IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_SensorEvents_time')
        CREATE INDEX IX_SensorEvents_time ON dbo.SensorEvents (recorded_at) INCLUDE (sensor_id, reading_value);
    """)
    op.execute("""
    IF NOT EXISTS (SELECT 1 FROM dbo.DimmingScenarios WHERE scenario_name = N'Стандартний')
    BEGIN
        INSERT INTO dbo.DimmingScenarios (scenario_name, description, wave_enabled, wave_boost_pct,
                                          wave_duration_sec, wave_luminaires_count, is_active)
        VALUES (N'Стандартний', N'Табл. 3 ТЗ: до 23:00 — 100 %, далі до світанку — 60 %; при русі — 100 %.',
                1, 100, 30, 3, 1);
        DECLARE @s1 INT = SCOPE_IDENTITY();
        INSERT INTO dbo.ScenarioRules (scenario_id, time_basis, start_time, end_time, offset_min, brightness_pct)
        VALUES (@s1, N'sunset', NULL, '23:00', 0, 100),
               (@s1, N'sunrise', '23:00', NULL, 0, 60);
    END
    """)
    op.execute("""
    IF NOT EXISTS (SELECT 1 FROM dbo.DimmingScenarios WHERE scenario_name = N'Нічний економний')
    BEGIN
        INSERT INTO dbo.DimmingScenarios (scenario_name, description, wave_enabled, wave_boost_pct,
                                          wave_duration_sec, wave_luminaires_count, is_active)
        VALUES (N'Нічний економний', N'Табл. 3 ТЗ: з 23:00 до 05:00 — 30 %; при русі — 100 % зі «світловою хвилею».',
                1, 100, 30, 5, 1);
        DECLARE @s2 INT = SCOPE_IDENTITY();
        INSERT INTO dbo.ScenarioRules (scenario_id, time_basis, start_time, end_time, offset_min, brightness_pct)
        VALUES (@s2, N'sunset', NULL, '23:00', 0, 100),
               (@s2, N'fixed', '23:00', '05:00', 0, 30),
               (@s2, N'sunrise', '05:00', NULL, 0, 100);
    END
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS IX_SensorEvents_time ON dbo.SensorEvents")
    op.execute("ALTER TABLE dbo.Zones DROP COLUMN IF EXISTS mode_until")
    op.execute("ALTER TABLE dbo.DimmingScenarios DROP CONSTRAINT IF EXISTS CK_Scenarios_wave_count")
    op.execute("ALTER TABLE dbo.DimmingScenarios DROP CONSTRAINT IF EXISTS DF_Scenarios_wave_count")
    op.execute("ALTER TABLE dbo.DimmingScenarios DROP COLUMN IF EXISTS wave_luminaires_count")
