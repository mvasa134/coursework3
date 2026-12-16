"""Initial schema for Street Lighting System

Revision ID: 001
Revises:
Create Date: 2024-01-15 10:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql

revision: str = "001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "Roles",
        sa.Column("role_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("role_name", sa.NVARCHAR(50), nullable=False),
        sa.Column("description", sa.NVARCHAR(255), nullable=True),
        sa.PrimaryKeyConstraint("role_id", name="PK_Roles"),
        sa.UniqueConstraint("role_name", name="UQ_Roles_role_name"),
        schema="dbo",
    )

    op.create_table(
        "Users",
        sa.Column("user_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("login", sa.NVARCHAR(50), nullable=False),
        sa.Column("password_hash", sa.NVARCHAR(255), nullable=False),
        sa.Column("full_name", sa.NVARCHAR(150), nullable=False),
        sa.Column("email", sa.NVARCHAR(150), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.PrimaryKeyConstraint("user_id", name="PK_Users"),
        sa.UniqueConstraint("login", name="UQ_Users_login"),
        sa.ForeignKeyConstraint(["role_id"], ["dbo.Roles.role_id"], name="FK_Users_role_id", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_Users_role_id", "Users", ["role_id"], schema="dbo")

    op.create_table(
        "Zones",
        sa.Column("zone_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("zone_name", sa.NVARCHAR(100), nullable=False),
        sa.Column("description", sa.NVARCHAR(255), nullable=True),
        sa.Column("latitude", sa.DECIMAL(9, 6), nullable=False),
        sa.Column("longitude", sa.DECIMAL(9, 6), nullable=False),
        sa.PrimaryKeyConstraint("zone_id", name="PK_Zones"),
        sa.UniqueConstraint("zone_name", name="UQ_Zones_zone_name"),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="CK_Zones_lat"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="CK_Zones_lon"),
        schema="dbo",
    )
    op.create_index("IX_Zones_coords", "Zones", ["latitude", "longitude"], schema="dbo")

    op.create_table(
        "Controllers",
        sa.Column("controller_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("zone_id", sa.Integer(), nullable=False),
        sa.Column("serial_number", sa.NVARCHAR(50), nullable=False),
        sa.Column("ip_address", sa.VARCHAR(45), nullable=True),
        sa.Column("firmware_version", sa.NVARCHAR(30), nullable=True),
        sa.Column("is_simulator", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.NVARCHAR(20), nullable=False, server_default=sa.text("N'offline'")),
        sa.Column("last_seen_at", sa.DateTime(), nullable=True),
        sa.Column("installed_at", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("controller_id", name="PK_Controllers"),
        sa.UniqueConstraint("serial_number", name="UQ_Controllers_serial_number"),
        sa.CheckConstraint("status IN (N'online', N'offline')", name="CK_Controllers_status"),
        sa.ForeignKeyConstraint(["zone_id"], ["dbo.Zones.zone_id"], name="FK_Controllers_zone_id", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_Controllers_zone", "Controllers", ["zone_id"], schema="dbo")
    op.create_index("IX_Controllers_status", "Controllers", ["status"], schema="dbo")

    op.create_table(
        "Luminaires",
        sa.Column("luminaire_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("controller_id", sa.Integer(), nullable=False),
        sa.Column("position_no", sa.Integer(), nullable=False),
        sa.Column("latitude", sa.DECIMAL(9, 6), nullable=False),
        sa.Column("longitude", sa.DECIMAL(9, 6), nullable=False),
        sa.Column("rated_power_w", sa.DECIMAL(6, 1), nullable=False),
        sa.Column("current_brightness_pct", sa.SmallInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("state", sa.NVARCHAR(20), nullable=False, server_default=sa.text("N'normal'")),
        sa.Column("installed_at", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("luminaire_id", name="PK_Luminaires"),
        sa.UniqueConstraint("controller_id", "position_no", name="UQ_Luminaires_pos"),
        sa.CheckConstraint("current_brightness_pct BETWEEN 0 AND 100", name="CK_Luminaires_brightness"),
        sa.CheckConstraint("state IN (N'normal', N'alarm', N'no_link')", name="CK_Luminaires_state"),
        sa.CheckConstraint("rated_power_w > 0", name="CK_Luminaires_power"),
        sa.ForeignKeyConstraint(["controller_id"], ["dbo.Controllers.controller_id"], name="FK_Luminaires_controller_id", ondelete="CASCADE"),
        schema="dbo",
    )
    op.create_index("IX_Luminaires_controller", "Luminaires", ["controller_id"], schema="dbo")
    op.create_index("IX_Luminaires_state", "Luminaires", ["state"], schema="dbo")
    op.create_index("IX_Luminaires_coords", "Luminaires", ["latitude", "longitude"], schema="dbo")

    op.create_table(
        "Sensors",
        sa.Column("sensor_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("controller_id", sa.Integer(), nullable=False),
        sa.Column("luminaire_id", sa.Integer(), nullable=True),
        sa.Column("sensor_type", sa.NVARCHAR(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("installed_at", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("sensor_id", name="PK_Sensors"),
        sa.CheckConstraint("sensor_type IN (N'motion', N'light')", name="CK_Sensors_type"),
        sa.ForeignKeyConstraint(["controller_id"], ["dbo.Controllers.controller_id"], name="FK_Sensors_controller_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["luminaire_id"], ["dbo.Luminaires.luminaire_id"], name="FK_Sensors_luminaire_id", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_Sensors_controller", "Sensors", ["controller_id"], schema="dbo")
    op.create_index("IX_Sensors_luminaire", "Sensors", ["luminaire_id"], schema="dbo")

    op.create_table(
        "Telemetry",
        sa.Column("telemetry_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("luminaire_id", sa.Integer(), nullable=False),
        sa.Column("measured_at", sa.DateTime(), nullable=False),
        sa.Column("voltage_v", sa.DECIMAL(6, 2), nullable=False),
        sa.Column("current_a", sa.DECIMAL(6, 3), nullable=False),
        sa.Column("power_w", sa.DECIMAL(7, 2), nullable=False),
        sa.Column("brightness_pct", sa.SmallInteger(), nullable=False),
        sa.Column("temperature_c", sa.DECIMAL(5, 2), nullable=True),
        sa.PrimaryKeyConstraint("telemetry_id", name="PK_Telemetry"),
        sa.CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Telemetry_brightness"),
        sa.ForeignKeyConstraint(["luminaire_id"], ["dbo.Luminaires.luminaire_id"], name="FK_Telemetry_luminaire_id", ondelete="CASCADE"),
        schema="dbo",
    )
    op.create_index("IX_Telemetry_lum_time", "Telemetry", ["luminaire_id", "measured_at"], schema="dbo")
    op.create_index("IX_Telemetry_time", "Telemetry", ["measured_at"], schema="dbo")

    op.create_table(
        "SensorEvents",
        sa.Column("event_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("sensor_id", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("reading_value", sa.DECIMAL(10, 2), nullable=False),
        sa.PrimaryKeyConstraint("event_id", name="PK_SensorEvents"),
        sa.ForeignKeyConstraint(["sensor_id"], ["dbo.Sensors.sensor_id"], name="FK_SensorEvents_sensor_id", ondelete="CASCADE"),
        schema="dbo",
    )
    op.create_index("IX_SensorEvents_sensor_time", "SensorEvents", ["sensor_id", "recorded_at"], schema="dbo")

    op.create_table(
        "DimmingScenarios",
        sa.Column("scenario_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("scenario_name", sa.NVARCHAR(100), nullable=False),
        sa.Column("description", sa.NVARCHAR(255), nullable=True),
        sa.Column("wave_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wave_boost_pct", sa.SmallInteger(), nullable=True),
        sa.Column("wave_duration_sec", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("scenario_id", name="PK_DimmingScenarios"),
        sa.UniqueConstraint("scenario_name", name="UQ_DimmingScenarios_scenario_name"),
        sa.CheckConstraint("wave_boost_pct IS NULL OR wave_boost_pct BETWEEN 0 AND 100", name="CK_Scenarios_wave"),
        sa.CheckConstraint("wave_duration_sec IS NULL OR wave_duration_sec > 0", name="CK_Scenarios_wave_dur"),
        sa.ForeignKeyConstraint(["created_by"], ["dbo.Users.user_id"], name="FK_DimmingScenarios_created_by", ondelete="SET NULL"),
        schema="dbo",
    )

    op.create_table(
        "ScenarioRules",
        sa.Column("rule_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=False),
        sa.Column("time_basis", sa.NVARCHAR(10), nullable=False, server_default=sa.text("N'fixed'")),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.Column("offset_min", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("brightness_pct", sa.SmallInteger(), nullable=False),
        sa.PrimaryKeyConstraint("rule_id", name="PK_ScenarioRules"),
        sa.CheckConstraint("time_basis IN (N'fixed', N'sunset', N'sunrise')", name="CK_Rules_basis"),
        sa.CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Rules_brightness"),
        sa.ForeignKeyConstraint(["scenario_id"], ["dbo.DimmingScenarios.scenario_id"], name="FK_ScenarioRules_scenario_id", ondelete="CASCADE"),
        schema="dbo",
    )
    op.create_index("IX_Rules_scenario", "ScenarioRules", ["scenario_id"], schema="dbo")

    op.create_table(
        "ZoneScenarios",
        sa.Column("zone_id", sa.Integer(), nullable=False),
        sa.Column("scenario_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("zone_id", "scenario_id", "valid_from", name="PK_ZoneScenarios"),
        sa.CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="CK_ZoneScenarios_dates"),
        sa.ForeignKeyConstraint(["zone_id"], ["dbo.Zones.zone_id"], name="FK_ZoneScenarios_zone_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scenario_id"], ["dbo.DimmingScenarios.scenario_id"], name="FK_ZoneScenarios_scenario_id", ondelete="CASCADE"),
        schema="dbo",
    )

    op.create_table(
        "BrightnessCommands",
        sa.Column("command_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("luminaire_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("brightness_pct", sa.SmallInteger(), nullable=False),
        sa.Column("source", sa.NVARCHAR(10), nullable=False),
        sa.Column("priority", mssql.TINYINT(), nullable=False, server_default=sa.text("1")),
        sa.Column("status", sa.NVARCHAR(10), nullable=False, server_default=sa.text("N'pending'")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("command_id", name="PK_BrightnessCommands"),
        sa.CheckConstraint("brightness_pct BETWEEN 0 AND 100", name="CK_Commands_brightness"),
        sa.CheckConstraint("source IN (N'schedule', N'wave', N'manual')", name="CK_Commands_source"),
        sa.CheckConstraint("status IN (N'pending', N'sent', N'confirmed', N'failed')", name="CK_Commands_status"),
        sa.CheckConstraint("source <> N'manual' OR user_id IS NOT NULL", name="CK_Commands_manual_user"),
        sa.ForeignKeyConstraint(["luminaire_id"], ["dbo.Luminaires.luminaire_id"], name="FK_BrightnessCommands_luminaire_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_BrightnessCommands_user_id", ondelete="SET NULL"),
        schema="dbo",
    )
    op.create_index("IX_Commands_lum_time", "BrightnessCommands", ["luminaire_id", "created_at"], schema="dbo")
    op.create_index("IX_Commands_status", "BrightnessCommands", ["status"], schema="dbo")

    op.create_table(
        "Thresholds",
        sa.Column("threshold_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("parameter_name", sa.NVARCHAR(20), nullable=False),
        sa.Column("min_value", sa.DECIMAL(10, 3), nullable=True),
        sa.Column("max_value", sa.DECIMAL(10, 3), nullable=True),
        sa.Column("severity", sa.NVARCHAR(10), nullable=False),
        sa.Column("description", sa.NVARCHAR(255), nullable=True),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.PrimaryKeyConstraint("threshold_id", name="PK_Thresholds"),
        sa.CheckConstraint("parameter_name IN (N'voltage', N'current', N'power', N'temperature')", name="CK_Thresholds_param"),
        sa.CheckConstraint("severity IN (N'low', N'medium', N'high', N'critical')", name="CK_Thresholds_sev"),
        sa.CheckConstraint("min_value IS NOT NULL OR max_value IS NOT NULL", name="CK_Thresholds_range"),
        sa.ForeignKeyConstraint(["updated_by"], ["dbo.Users.user_id"], name="FK_Thresholds_updated_by", ondelete="SET NULL"),
        schema="dbo",
    )

    op.create_table(
        "Incidents",
        sa.Column("incident_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("luminaire_id", sa.Integer(), nullable=False),
        sa.Column("threshold_id", sa.Integer(), nullable=True),
        sa.Column("incident_type", sa.NVARCHAR(50), nullable=False),
        sa.Column("severity", sa.NVARCHAR(10), nullable=False),
        sa.Column("status", sa.NVARCHAR(15), nullable=False, server_default=sa.text("N'open'")),
        sa.Column("measured_value", sa.DECIMAL(10, 3), nullable=True),
        sa.Column("detected_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("incident_id", name="PK_Incidents"),
        sa.CheckConstraint("severity IN (N'low', N'medium', N'high', N'critical')", name="CK_Incidents_sev"),
        sa.CheckConstraint("status IN (N'open', N'in_progress', N'resolved')", name="CK_Incidents_status"),
        sa.CheckConstraint("resolved_at IS NULL OR resolved_at >= detected_at", name="CK_Incidents_dates"),
        sa.ForeignKeyConstraint(["luminaire_id"], ["dbo.Luminaires.luminaire_id"], name="FK_Incidents_luminaire_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["threshold_id"], ["dbo.Thresholds.threshold_id"], name="FK_Incidents_threshold_id", ondelete="SET NULL"),
        schema="dbo",
    )
    op.create_index("IX_Incidents_status", "Incidents", ["status", "severity"], schema="dbo")
    op.create_index("IX_Incidents_lum", "Incidents", ["luminaire_id", "detected_at"], schema="dbo")

    op.create_table(
        "WorkOrders",
        sa.Column("work_order_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("incident_id", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("assigned_to", sa.Integer(), nullable=True),
        sa.Column("status", sa.NVARCHAR(15), nullable=False, server_default=sa.text("N'new'")),
        sa.Column("description", sa.NVARCHAR(500), nullable=True),
        sa.Column("resolution_note", sa.NVARCHAR(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("work_order_id", name="PK_WorkOrders"),
        sa.UniqueConstraint("incident_id", name="UQ_WorkOrders_incident_id"),
        sa.CheckConstraint("status IN (N'new', N'assigned', N'in_progress', N'closed')", name="CK_WorkOrders_status"),
        sa.CheckConstraint("closed_at IS NULL OR closed_at >= created_at", name="CK_WorkOrders_dates"),
        sa.ForeignKeyConstraint(["incident_id"], ["dbo.Incidents.incident_id"], name="FK_WorkOrders_incident_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["dbo.Users.user_id"], name="FK_WorkOrders_created_by", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["assigned_to"], ["dbo.Users.user_id"], name="FK_WorkOrders_assigned_to", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_WorkOrders_assignee", "WorkOrders", ["assigned_to", "status"], schema="dbo")

    op.create_table(
        "NotificationChannels",
        sa.Column("channel_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("channel_name", sa.NVARCHAR(30), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("channel_id", name="PK_NotificationChannels"),
        sa.UniqueConstraint("channel_name", name="UQ_NotificationChannels_channel_name"),
        schema="dbo",
    )

    op.create_table(
        "UserChannels",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("channel_id", sa.Integer(), nullable=False),
        sa.Column("address", sa.NVARCHAR(255), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "channel_id", name="PK_UserChannels"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_UserChannels_user_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["channel_id"], ["dbo.NotificationChannels.channel_id"], name="FK_UserChannels_channel_id", ondelete="CASCADE"),
        schema="dbo",
    )

    op.create_table(
        "Notifications",
        sa.Column("notification_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("incident_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("channel_id", sa.Integer(), nullable=False),
        sa.Column("message", sa.NVARCHAR(500), nullable=False),
        sa.Column("status", sa.NVARCHAR(10), nullable=False, server_default=sa.text("N'queued'")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("notification_id", name="PK_Notifications"),
        sa.CheckConstraint("status IN (N'queued', N'sent', N'failed')", name="CK_Notifications_status"),
        sa.ForeignKeyConstraint(["incident_id"], ["dbo.Incidents.incident_id"], name="FK_Notifications_incident_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_Notifications_user_id", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["channel_id"], ["dbo.NotificationChannels.channel_id"], name="FK_Notifications_channel_id", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_Notifications_incident", "Notifications", ["incident_id"], schema="dbo")

    op.create_table(
        "AuditLog",
        sa.Column("audit_id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("action_type", sa.NVARCHAR(50), nullable=False),
        sa.Column("entity_name", sa.NVARCHAR(50), nullable=True),
        sa.Column("entity_id", sa.BigInteger(), nullable=True),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.PrimaryKeyConstraint("audit_id", name="PK_AuditLog"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_AuditLog_user_id", ondelete="NO ACTION"),
        schema="dbo",
    )
    op.create_index("IX_AuditLog_user_time", "AuditLog", ["user_id", "created_at"], schema="dbo")
    op.create_index("IX_AuditLog_time", "AuditLog", ["created_at"], schema="dbo")
    op.create_index("IX_AuditLog_entity", "AuditLog", ["entity_name", "entity_id"], schema="dbo")

    op.create_table(
        "Reports",
        sa.Column("report_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("report_type", sa.NVARCHAR(50), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False),
        sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("file_format", sa.NVARCHAR(10), nullable=False),
        sa.Column("file_path", sa.NVARCHAR(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("SYSUTCDATETIME()")),
        sa.PrimaryKeyConstraint("report_id", name="PK_Reports"),
        sa.CheckConstraint("file_format IN (N'PDF', N'Excel')", name="CK_Reports_format"),
        sa.CheckConstraint("period_to >= period_from", name="CK_Reports_period"),
        sa.ForeignKeyConstraint(["user_id"], ["dbo.Users.user_id"], name="FK_Reports_user_id", ondelete="CASCADE"),
        schema="dbo",
    )

    op.create_table(
        "EnergySavings",
        sa.Column("saving_id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("zone_id", sa.Integer(), nullable=False),
        sa.Column("period_date", sa.Date(), nullable=False),
        sa.Column("actual_kwh", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("baseline_kwh", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("co2_saved_kg", sa.DECIMAL(12, 3), nullable=False),
        sa.Column("savings_kwh", sa.DECIMAL(12, 3), sa.Computed("baseline_kwh - actual_kwh", persisted=True), nullable=False),
        sa.PrimaryKeyConstraint("saving_id", name="PK_EnergySavings"),
        sa.UniqueConstraint("zone_id", "period_date", name="UQ_Savings_zone_date"),
        sa.CheckConstraint("actual_kwh >= 0 AND baseline_kwh >= 0", name="CK_Savings_nonneg"),
        sa.ForeignKeyConstraint(["zone_id"], ["dbo.Zones.zone_id"], name="FK_EnergySavings_zone_id", ondelete="CASCADE"),
        schema="dbo",
    )

    op.execute("""
    CREATE TRIGGER dbo.trg_AuditLog_Immutable
    ON dbo.AuditLog
    INSTEAD OF UPDATE, DELETE
    AS
    BEGIN
        SET NOCOUNT ON;
        THROW 50001, N'Журнал аудиту не підлягає редагуванню або видаленню.', 1;
    END;
    """)

    op.execute("""
    CREATE VIEW dbo.vw_LuminaireStatus
    AS
    SELECT l.luminaire_id, z.zone_name, c.serial_number AS controller,
           l.latitude, l.longitude, l.current_brightness_pct, l.state, c.status AS controller_status
    FROM dbo.Luminaires l
    JOIN dbo.Controllers c ON c.controller_id = l.controller_id
    JOIN dbo.Zones z ON z.zone_id = c.zone_id;
    """)

    op.bulk_insert(
        sa.table(
            "Roles",
            sa.column("role_name", sa.NVARCHAR),
            sa.column("description", sa.NVARCHAR),
            schema="dbo",
        ),
        [
            {"role_name": "Адміністратор", "description": "Керування користувачами, ролями, сценаріями та порогами"},
            {"role_name": "Диспетчер", "description": "Моніторинг мережі, ручне керування яскравістю, наряди"},
            {"role_name": "Інженер", "description": "Виконання нарядів на ремонт"},
            {"role_name": "Аналітик", "description": "Перегляд аналітики, звіти, розрахунок економії"},
        ],
    )

    op.bulk_insert(
        sa.table(
            "NotificationChannels",
            sa.column("channel_name", sa.NVARCHAR),
            sa.column("is_enabled", sa.Boolean),
            schema="dbo",
        ),
        [
            {"channel_name": "Telegram", "is_enabled": True},
            {"channel_name": "WebPush", "is_enabled": True},
            {"channel_name": "Email", "is_enabled": True},
        ],
    )

    op.bulk_insert(
        sa.table(
            "Thresholds",
            sa.column("parameter_name", sa.NVARCHAR),
            sa.column("min_value", sa.DECIMAL),
            sa.column("max_value", sa.DECIMAL),
            sa.column("severity", sa.NVARCHAR),
            sa.column("description", sa.NVARCHAR),
            schema="dbo",
        ),
        [
            {"parameter_name": "voltage", "min_value": 180, "max_value": 250, "severity": "high", "description": "Вихід напруги за допустимі межі (перенапруга / просідання)"},
            {"parameter_name": "current", "min_value": None, "max_value": 2.5, "severity": "critical", "description": "Перевищення струму — коротке замикання"},
            {"parameter_name": "power", "min_value": 5, "max_value": None, "severity": "medium", "description": "Занизька потужність — вихід LED-модуля з ладу"},
            {"parameter_name": "temperature", "min_value": None, "max_value": 85, "severity": "high", "description": "Перегрів драйвера світильника"},
        ],
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS dbo.vw_LuminaireStatus")
    op.execute("DROP TRIGGER IF EXISTS dbo.trg_AuditLog_Immutable")

    op.drop_table("EnergySavings", schema="dbo")
    op.drop_table("Reports", schema="dbo")
    op.drop_table("AuditLog", schema="dbo")
    op.drop_table("Notifications", schema="dbo")
    op.drop_table("UserChannels", schema="dbo")
    op.drop_table("NotificationChannels", schema="dbo")
    op.drop_table("WorkOrders", schema="dbo")
    op.drop_table("Incidents", schema="dbo")
    op.drop_table("Thresholds", schema="dbo")
    op.drop_table("BrightnessCommands", schema="dbo")
    op.drop_table("ZoneScenarios", schema="dbo")
    op.drop_table("ScenarioRules", schema="dbo")
    op.drop_table("DimmingScenarios", schema="dbo")
    op.drop_table("SensorEvents", schema="dbo")
    op.drop_table("Telemetry", schema="dbo")
    op.drop_table("Sensors", schema="dbo")
    op.drop_table("Luminaires", schema="dbo")
    op.drop_table("Controllers", schema="dbo")
    op.drop_table("Zones", schema="dbo")
    op.drop_table("Users", schema="dbo")
    op.drop_table("Roles", schema="dbo")