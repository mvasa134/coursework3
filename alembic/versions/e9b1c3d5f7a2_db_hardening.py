"""Посилення схеми БД: довідники, обмеження цілісності, індекси FK, DATETIME2, представлення, процедура.

Що робить міграція:
1. Довідники доменних класифікаторів (3НФ): Severities, IncidentTypes, IncidentStatuses,
   WorkOrderStatuses, LuminaireStates, ZoneModes. Колонки-коди посилаються на них зовнішніми ключами
   (замість CHECK зі «вшитим» списком значень). Значення кодів не змінюються — застосунок працює як раніше.
2. Історію аварій захищено на рівні БД: Incidents → Luminaires і Luminaires → Controllers тепер
   NO ACTION (раніше CASCADE могли стерти журнал аварій), плюс тригер trg_Incidents_NoDelete.
3. Нові CHECK: координати світильників, фізичні діапазони телеметрії, узгодженість «статус ↔ дата»
   для аварій і нарядів, мін ≤ макс у порогах, формат email, строк дії токенів тощо.
4. Індекси на всі зовнішні ключі, що їх не мали.
5. DATETIME → DATETIME2(3) для всіх позначок часу (UTC); Zones.mode → NVARCHAR.
6. Представлення для звітів (vw_OpenIncidents, vw_WorkOrderSummary, vw_ZoneEnergyMonthly)
   і процедура пакетного очищення часових рядів usp_PurgeTimeSeries (використовує data_retention).

Revision ID: e9b1c3d5f7a2
Revises: d4f6a8c0e2b1
"""
from alembic import op
from sqlalchemy import text

revision = "e9b1c3d5f7a2"
down_revision = "d4f6a8c0e2b1"
branch_labels = None
depends_on = None


LOOKUPS = {
    "Severities": (10, "severity_rank TINYINT NOT NULL CONSTRAINT UQ_Severities_rank UNIQUE", [
        ("critical", "Критична", 1), ("high", "Висока", 2), ("medium", "Середня", 3), ("low", "Низька", 4)]),
    "IncidentStatuses": (15, "is_final BIT NOT NULL, sort_order TINYINT NOT NULL", [
        ("open", "Відкрита", 0, 1), ("in_progress", "У роботі", 0, 2),
        ("verifying", "На перевірці", 0, 3), ("resolved", "Вирішена", 1, 4)]),
    "WorkOrderStatuses": (15, "is_final BIT NOT NULL, sort_order TINYINT NOT NULL", [
        ("new", "Новий", 0, 1), ("assigned", "Призначено", 0, 2), ("in_progress", "У роботі", 0, 3),
        ("verifying", "На перевірці", 0, 4), ("closed", "Закрито", 1, 5)]),
    "LuminaireStates": (20, "", [("normal", "Норма"), ("alarm", "Аварія"), ("no_link", "Немає зв’язку")]),
    "ZoneModes": (20, "", [("normal", "Стандартний"), ("holiday", "Святковий"), ("curfew", "Комендантська година")]),
}

INCIDENT_TYPES = [
    ("phase_loss", "Втрата фази", "power", 1, "Напруга < 50 В на одній фазі ШУВО при нормі на інших"),
    ("overvoltage", "Перенапруга", "power", 1, "Напруга > 253 В довше 60 с"),
    ("undervoltage", "Занижена напруга", "power", 1, "Напруга < 207 В довше 60 с"),
    ("overcurrent", "Перевищення струму", "power", 1, "Струм вище порогу з таблиці Thresholds"),
    ("overpower", "Перевищення потужності", "power", 1, "Потужність вище порогу з таблиці Thresholds"),
    ("short_circuit", "Коротке замикання", "luminaire", 0, "Струм > 150 % номіналу, Iном = P / (230 · 0,95)"),
    ("led_failure", "Відмова LED", "luminaire", 0, "Потужність < 50 % очікуваної при яскравості ≥ 10 %"),
    ("overheating", "Перегрів", "luminaire", 1, "Температура вище порогу з таблиці Thresholds"),
    ("no_link", "Немає відповіді", "link", 1, "ШУВО не відповідає на ping / не надсилає телеметрію"),
]

LOOKUP_FKS = [
    ("Incidents", "severity", "Severities", "%[[]severity]%critical%",
     "[severity]=N'critical' OR [severity]=N'high' OR [severity]=N'medium' OR [severity]=N'low'"),
    ("Thresholds", "severity", "Severities", "%[[]severity]%critical%",
     "[severity]=N'critical' OR [severity]=N'high' OR [severity]=N'medium' OR [severity]=N'low'"),
    ("Incidents", "status", "IncidentStatuses", "%[[]status]%verifying%",
     "[status]=N'open' OR [status]=N'in_progress' OR [status]=N'verifying' OR [status]=N'resolved'"),
    ("WorkOrders", "status", "WorkOrderStatuses", "%[[]status]%assigned%",
     "[status]=N'new' OR [status]=N'assigned' OR [status]=N'in_progress' OR [status]=N'verifying' OR [status]=N'closed'"),
    ("Luminaires", "state", "LuminaireStates", "%[[]state]%no_link%",
     "[state]=N'normal' OR [state]=N'alarm' OR [state]=N'no_link'"),
    ("Incidents", "incident_type", "IncidentTypes", None, None),
    ("Zones", "mode", "ZoneModes", None, None),
]

CHECKS = [
    ("Luminaires", "CK_Luminaires_latitude", "[latitude] BETWEEN -90 AND 90"),
    ("Luminaires", "CK_Luminaires_longitude", "[longitude] BETWEEN -180 AND 180"),
    ("Luminaires", "CK_Luminaires_position", "[position_no] >= 1"),
    ("Zones", "CK_Zones_min_brightness", "[min_brightness_pct] BETWEEN 0 AND 100"),
    ("Telemetry", "CK_Telemetry_voltage", "[voltage_v] IS NULL OR [voltage_v] BETWEEN 0 AND 500"),
    ("Telemetry", "CK_Telemetry_current", "[current_a] IS NULL OR [current_a] >= 0"),
    ("Telemetry", "CK_Telemetry_power", "[power_w] IS NULL OR [power_w] >= 0"),
    ("Telemetry", "CK_Telemetry_temperature", "[temperature_c] IS NULL OR [temperature_c] BETWEEN -60 AND 150"),
    ("Telemetry", "CK_Telemetry_cos_phi", "[cos_phi] IS NULL OR [cos_phi] BETWEEN 0 AND 1"),
    ("SensorEvents", "CK_SensorEvents_reading", "[reading_value] >= 0"),
    ("Thresholds", "CK_Thresholds_min_le_max", "[min_value] IS NULL OR [max_value] IS NULL OR [min_value] <= [max_value]"),
    ("BrightnessCommands", "CK_Commands_priority", "[priority] BETWEEN 0 AND 10"),
    ("Incidents", "CK_Incidents_resolved_state",
     "([status] = N'resolved' AND [resolved_at] IS NOT NULL) OR ([status] <> N'resolved' AND [resolved_at] IS NULL)"),
    ("Incidents", "CK_Incidents_closure_request",
     "[closure_requested_at] IS NULL OR [closure_requested_at] >= [detected_at]"),
    ("WorkOrders", "CK_WorkOrders_closed_state",
     "([status] = N'closed' AND [closed_at] IS NOT NULL) OR ([status] <> N'closed' AND [closed_at] IS NULL)"),
    ("Users", "CK_Users_failed_attempts", "[failed_login_attempts] >= 0"),
    ("Users", "CK_Users_email_format", "[email] IS NULL OR [email] LIKE N'%_@_%._%'"),
    ("UserTokens", "CK_UserTokens_expiry", "[expires_at] > [created_at]"),
]

FK_INDEXES = [
    ("Notifications", "IX_Notifications_user", "user_id, created_at DESC"),
    ("Notifications", "IX_Notifications_channel", "channel_id"),
    ("UserChannels", "IX_UserChannels_channel", "channel_id"),
    ("WorkOrders", "IX_WorkOrders_creator", "created_by"),
    ("BrightnessCommands", "IX_Commands_user", "user_id"),
    ("Reports", "IX_Reports_user", "user_id, created_at DESC"),
    ("Incidents", "IX_Incidents_threshold", "threshold_id"),
    ("Incidents", "IX_Incidents_closure_by", "closure_requested_by"),
    ("ZoneScenarios", "IX_ZoneScenarios_scenario", "scenario_id"),
    ("DimmingScenarios", "IX_DimmingScenarios_creator", "created_by"),
    ("Thresholds", "IX_Thresholds_updated_by", "updated_by"),
    ("Incidents", "IX_Incidents_type", "incident_type, detected_at"),
    ("Incidents", "IX_Incidents_severity", "severity"),
    ("Thresholds", "IX_Thresholds_severity", "severity"),
    ("WorkOrders", "IX_WorkOrders_status", "status, created_at DESC"),
    ("Zones", "IX_Zones_mode", "mode"),
]

HISTORY_FKS = [
    ("Incidents", "luminaire_id", "Luminaires", "luminaire_id"),
    ("Luminaires", "controller_id", "Controllers", "controller_id"),
]


def _q(sql, **params):
    return op.get_bind().execute(text(sql), params).fetchall()


def _x(sql):
    op.execute(text(sql))


def _fk_name(table, column, ref_table):
    rows = _q("""
        SELECT fk.name FROM sys.foreign_keys fk
        JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
        WHERE fk.parent_object_id = OBJECT_ID(:t) AND fk.referenced_object_id = OBJECT_ID(:r)
          AND COL_NAME(fkc.parent_object_id, fkc.parent_column_id) = :c""",
              t=f"dbo.{table}", r=f"dbo.{ref_table}", c=column)
    return rows[0][0] if rows else None


def _set_fk_action(table, column, ref_table, ref_column, action):
    name = _fk_name(table, column, ref_table) or f"FK_{table}_{column}"
    if _fk_name(table, column, ref_table):
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT [{name}]")
    _x(f"ALTER TABLE dbo.[{table}] WITH CHECK ADD CONSTRAINT [{name}] FOREIGN KEY ([{column}]) "
       f"REFERENCES dbo.[{ref_table}] ([{ref_column}]) ON DELETE {action}")


def _alter_columns(changes):
    """ALTER COLUMN для кількох колонок: тимчасово знімає залежні індекси, CHECK, DEFAULT і статистику,
    змінює тип і відновлює все як було. changes: [(table, column, new_type_sql)]."""
    cols = {(t, c) for t, c, _ in changes}
    idx_defs, checks, defaults, stats = {}, {}, {}, set()
    for table, col in cols:
        tid = f"dbo.{table}"
        for (name, is_unique, is_uc, flt) in _q("""
                SELECT DISTINCT i.name, i.is_unique, i.is_unique_constraint, i.filter_definition
                FROM sys.indexes i JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
                WHERE i.object_id = OBJECT_ID(:t) AND COL_NAME(ic.object_id, ic.column_id) = :c
                  AND i.is_primary_key = 0 AND i.type > 0""", t=tid, c=col):
            if (table, name) in idx_defs:
                continue
            parts = _q("""
                SELECT COL_NAME(ic.object_id, ic.column_id), ic.is_descending_key, ic.is_included_column
                FROM sys.index_columns ic JOIN sys.indexes i ON i.object_id = ic.object_id AND i.index_id = ic.index_id
                WHERE i.object_id = OBJECT_ID(:t) AND i.name = :n ORDER BY ic.is_included_column, ic.key_ordinal, ic.index_column_id""",
                       t=tid, n=name)
            keys = ", ".join(f"[{p[0]}]{' DESC' if p[1] else ''}" for p in parts if not p[2])
            inc = ", ".join(f"[{p[0]}]" for p in parts if p[2])
            idx_defs[(table, name)] = (is_unique, is_uc, flt, keys, inc)
        for (name, definition) in _q("""
                SELECT name, definition FROM sys.check_constraints
                WHERE parent_object_id = OBJECT_ID(:t) AND definition LIKE :p""", t=tid, p=f"%[[]{col}]%"):
            checks[(table, name)] = definition
        for (name, definition) in _q("""
                SELECT dc.name, dc.definition FROM sys.default_constraints dc
                WHERE dc.parent_object_id = OBJECT_ID(:t) AND COL_NAME(dc.parent_object_id, dc.parent_column_id) = :c""",
                                     t=tid, c=col):
            defaults[(table, name)] = (col, definition)
        for (name,) in _q("""
                SELECT s.name FROM sys.stats s JOIN sys.stats_columns sc ON sc.object_id = s.object_id AND sc.stats_id = s.stats_id
                WHERE s.object_id = OBJECT_ID(:t) AND COL_NAME(sc.object_id, sc.column_id) = :c
                  AND (s.auto_created = 1 OR s.user_created = 1)""", t=tid, c=col):
            stats.add((table, name))

    for (table, name) in checks:
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT [{name}]")
    for (table, name) in defaults:
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT [{name}]")
    for (table, name), (_, is_uc, *_rest) in idx_defs.items():
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT [{name}]" if is_uc else f"DROP INDEX [{name}] ON dbo.[{table}]")
    for (table, name) in stats:
        _x(f"DROP STATISTICS dbo.[{table}].[{name}]")

    for table, col, new_type in changes:
        nullable = _q("SELECT is_nullable FROM sys.columns WHERE object_id = OBJECT_ID(:t) AND name = :c",
                      t=f"dbo.{table}", c=col)[0][0]
        _x(f"ALTER TABLE dbo.[{table}] ALTER COLUMN [{col}] {new_type} {'NULL' if nullable else 'NOT NULL'}")

    for (table, name), (is_unique, is_uc, flt, keys, inc) in idx_defs.items():
        if is_uc:
            _x(f"ALTER TABLE dbo.[{table}] ADD CONSTRAINT [{name}] UNIQUE ({keys})")
        else:
            _x(f"CREATE {'UNIQUE ' if is_unique else ''}INDEX [{name}] ON dbo.[{table}] ({keys})"
               + (f" INCLUDE ({inc})" if inc else "") + (f" WHERE {flt}" if flt else ""))
    for (table, name), (col, definition) in defaults.items():
        _x(f"ALTER TABLE dbo.[{table}] ADD CONSTRAINT [{name}] DEFAULT {definition} FOR [{col}]")
    for (table, name), definition in checks.items():
        _x(f"ALTER TABLE dbo.[{table}] WITH CHECK ADD CONSTRAINT [{name}] CHECK {definition}")


def _datetime_columns(type_name):
    return [(r[0], r[1]) for r in _q("""
        SELECT t.name, c.name FROM sys.columns c
        JOIN sys.tables t ON t.object_id = c.object_id AND t.schema_id = SCHEMA_ID('dbo')
        JOIN sys.types ty ON ty.user_type_id = c.user_type_id
        WHERE ty.name = :n AND c.is_computed = 0 ORDER BY t.name, c.column_id""", n=type_name)]


VIEWS = {
    "vw_OpenIncidents": """
CREATE VIEW dbo.vw_OpenIncidents
AS
/* Незакриті аварії з місцем, типом, критичністю і нарядом — для диспетчерських звітів */
SELECT i.incident_id, i.detected_at, DATEDIFF(MINUTE, i.detected_at, SYSUTCDATETIME()) AS age_min,
       i.incident_type, it.title_uk AS incident_type_uk, it.category,
       i.severity, sv.title_uk AS severity_uk, sv.severity_rank,
       i.status, st.title_uk AS status_uk, i.measured_value,
       l.luminaire_id, l.position_no, l.latitude, l.longitude,
       c.controller_id, c.serial_number AS controller_serial, z.zone_id, z.zone_name,
       i.work_order_id, wo.status AS work_order_status, wo.assigned_to
FROM dbo.Incidents i
JOIN dbo.IncidentTypes it ON it.code = i.incident_type
JOIN dbo.Severities sv ON sv.code = i.severity
JOIN dbo.IncidentStatuses st ON st.code = i.status
JOIN dbo.Luminaires l ON l.luminaire_id = i.luminaire_id
JOIN dbo.Controllers c ON c.controller_id = l.controller_id
JOIN dbo.Zones z ON z.zone_id = c.zone_id
LEFT JOIN dbo.WorkOrders wo ON wo.work_order_id = i.work_order_id
WHERE st.is_final = 0;
""",
    "vw_WorkOrderSummary": """
CREATE VIEW dbo.vw_WorkOrderSummary
AS
/* Наряд і зведення по його аваріях (наряд може охоплювати кілька аварій) */
SELECT wo.work_order_id, wo.status, ws.title_uk AS status_uk, wo.created_at, wo.closed_at,
       DATEDIFF(MINUTE, wo.created_at, COALESCE(wo.closed_at, SYSUTCDATETIME())) AS duration_min,
       wo.assigned_to, u.full_name AS engineer_name, CAST(CASE WHEN wo.created_by IS NULL THEN 1 ELSE 0 END AS BIT) AS is_auto,
       COUNT(i.incident_id) AS incidents_total,
       SUM(CASE WHEN i.status <> N'resolved' THEN 1 ELSE 0 END) AS incidents_open,
       MIN(sv.severity_rank) AS top_severity_rank,
       COUNT(DISTINCT l.controller_id) AS controllers_count
FROM dbo.WorkOrders wo
JOIN dbo.WorkOrderStatuses ws ON ws.code = wo.status
LEFT JOIN dbo.Users u ON u.user_id = wo.assigned_to
LEFT JOIN dbo.Incidents i ON i.work_order_id = wo.work_order_id
LEFT JOIN dbo.Severities sv ON sv.code = i.severity
LEFT JOIN dbo.Luminaires l ON l.luminaire_id = i.luminaire_id
GROUP BY wo.work_order_id, wo.status, ws.title_uk, wo.created_at, wo.closed_at, wo.assigned_to, u.full_name, wo.created_by;
""",
    "vw_ZoneEnergyMonthly": """
CREATE VIEW dbo.vw_ZoneEnergyMonthly
AS
/* Помісячна економія енергії та CO₂ по зонах (FR-6.1) */
SELECT z.zone_id, z.zone_name, DATEFROMPARTS(YEAR(e.period_date), MONTH(e.period_date), 1) AS month_start,
       SUM(e.baseline_kwh) AS baseline_kwh, SUM(e.actual_kwh) AS actual_kwh, SUM(e.savings_kwh) AS savings_kwh,
       CAST(100.0 * SUM(e.savings_kwh) / NULLIF(SUM(e.baseline_kwh), 0) AS DECIMAL(5, 1)) AS savings_pct,
       SUM(e.co2_saved_kg) AS co2_saved_kg
FROM dbo.EnergySavings e
JOIN dbo.Zones z ON z.zone_id = e.zone_id
GROUP BY z.zone_id, z.zone_name, DATEFROMPARTS(YEAR(e.period_date), MONTH(e.period_date), 1);
""",
}

PROC = """
CREATE PROCEDURE dbo.usp_PurgeTimeSeries
    @table  SYSNAME,
    @before DATETIME2(3),
    @batch  INT = 10000
AS
/* Видалити ОДИН пакет записів часового ряду, старших за @before (ТЗ п. 4.5: телеметрія — 12 міс.).
   Викликається в циклі з комітом після кожного пакета, щоб не тримати довгу блокуючу транзакцію.
   Повертає кількість видалених рядків. Таблиці — лише з білого списку (без динамічного SQL). */
BEGIN
    SET NOCOUNT ON;
    IF @batch IS NULL OR @batch < 1 OR @batch > 100000
        THROW 50010, N'@batch має бути в межах 1..100000', 1;
    IF @table = N'Telemetry'
        DELETE TOP (@batch) FROM dbo.Telemetry WHERE measured_at < @before;
    ELSE IF @table = N'SensorEvents'
        DELETE TOP (@batch) FROM dbo.SensorEvents WHERE recorded_at < @before;
    ELSE
        THROW 50011, N'Очищення дозволене лише для Telemetry і SensorEvents', 1;
    SELECT @@ROWCOUNT AS deleted;
END;
"""

TRIGGER = """
CREATE TRIGGER dbo.trg_Incidents_NoDelete
ON dbo.Incidents
INSTEAD OF DELETE
AS
BEGIN
    /* Журнал аварій не видаляється (ТЗ п. 4.5): аварію можна лише закрити */
    SET NOCOUNT ON;
    IF EXISTS (SELECT 1 FROM deleted)
        THROW 50002, N'Журнал аварій не підлягає видаленню — закрийте аварію замість видалення.', 1;
END;
"""


def upgrade() -> None:
    for table, (n, extra, rows) in LOOKUPS.items():
        _x(f"CREATE TABLE dbo.[{table}] (code NVARCHAR({n}) NOT NULL CONSTRAINT PK_{table} PRIMARY KEY, "
           f"title_uk NVARCHAR(60) NOT NULL{', ' + extra if extra else ''})")
        for row in rows:
            vals = ", ".join(f"N'{v}'" if isinstance(v, str) else str(v) for v in row)
            _x(f"INSERT INTO dbo.[{table}] VALUES ({vals})")
    _x("""CREATE TABLE dbo.IncidentTypes (
            code NVARCHAR(50) NOT NULL CONSTRAINT PK_IncidentTypes PRIMARY KEY,
            title_uk NVARCHAR(60) NOT NULL,
            category NVARCHAR(15) NOT NULL CONSTRAINT CK_IncidentTypes_category CHECK (category IN (N'power', N'luminaire', N'link')),
            auto_resolve BIT NOT NULL,
            rule_uk NVARCHAR(200) NOT NULL)""")
    for code, title, cat, auto, rule in INCIDENT_TYPES:
        _x(f"INSERT INTO dbo.IncidentTypes VALUES (N'{code}', N'{title}', N'{cat}', {auto}, N'{rule}')")

    _alter_columns([(t, c, "DATETIME2(3)") for t, c in _datetime_columns("datetime")]
                   + [("Zones", "mode", "NVARCHAR(20)")])
    _x("UPDATE dbo.Zones SET mode = N'normal' WHERE mode IS NULL OR mode NOT IN (SELECT code FROM dbo.ZoneModes)")

    for table, col, ref, ck_like, _ in LOOKUP_FKS:
        if ck_like:
            for (name,) in _q("SELECT name FROM sys.check_constraints WHERE parent_object_id = OBJECT_ID(:t) AND definition LIKE :p",
                              t=f"dbo.{table}", p=ck_like):
                _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT [{name}]")
        _x(f"ALTER TABLE dbo.[{table}] WITH CHECK ADD CONSTRAINT [FK_{table}_{col}_{ref}] "
           f"FOREIGN KEY ([{col}]) REFERENCES dbo.[{ref}] (code)")

    for table, col, ref, ref_col in HISTORY_FKS:
        _set_fk_action(table, col, ref, ref_col, "NO ACTION")
    _x(TRIGGER)

    for table, name, expr in CHECKS:
        _x(f"ALTER TABLE dbo.[{table}] WITH CHECK ADD CONSTRAINT [{name}] CHECK ({expr})")

    for table, name, cols in FK_INDEXES:
        _x(f"CREATE INDEX [{name}] ON dbo.[{table}] ({cols})")

    for sql in VIEWS.values():
        _x(sql)
    _x(PROC)

    for table, desc in TABLE_DESCRIPTIONS.items():
        _x(f"EXEC sys.sp_addextendedproperty N'MS_Description', N'{desc}', N'SCHEMA', N'dbo', N'TABLE', N'{table}'")


TABLE_DESCRIPTIONS = {
    "Zones": "Вулиці / зони освітлення з режимом роботи",
    "Controllers": "Шафи управління вуличним освітленням (ШУВО)",
    "Luminaires": "Світильники на лінії ШУВО",
    "Sensors": "Датчики руху та освітленості",
    "SensorEvents": "Події датчиків (часовий ряд)",
    "Telemetry": "Вимірювання U, I, P, t° світильників (часовий ряд, 12 міс.)",
    "BrightnessCommands": "Команди зміни яскравості, надіслані на ШУВО",
    "Incidents": "Журнал аварій (не видаляється)",
    "WorkOrders": "Наряди на ремонт; наряд може охоплювати кілька аварій",
    "Thresholds": "Порогові значення параметрів для діагностики",
    "DimmingScenarios": "Сценарії димування",
    "ScenarioRules": "Правила сценарію: час (фіксований / від заходу / до сходу) і яскравість",
    "ZoneScenarios": "Призначення сценаріїв зонам у періоді дії",
    "EnergySavings": "Добова економія енергії та CO₂ по зонах",
    "Users": "Користувачі системи",
    "Roles": "Ролі доступу (табл. 4 ТЗ)",
    "UserTokens": "Одноразові токени: активація, скидання пароля, прив’язка Telegram",
    "NotificationChannels": "Канали сповіщень: Telegram, Email, Web Push",
    "UserChannels": "Підписки користувачів на канали",
    "Notifications": "Черга й історія сповіщень",
    "Reports": "Згенеровані звіти PDF / Excel",
    "AuditLog": "Журнал аудиту дій користувачів (незмінний)",
    "Severities": "Довідник: рівні критичності",
    "IncidentTypes": "Довідник: типи аварій і правила виявлення (табл. 2 ТЗ)",
    "IncidentStatuses": "Довідник: статуси аварій",
    "WorkOrderStatuses": "Довідник: статуси нарядів",
    "LuminaireStates": "Довідник: стани світильників",
    "ZoneModes": "Довідник: режими роботи зон",
}


def downgrade() -> None:
    for table in TABLE_DESCRIPTIONS:
        if _q("SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID(:t) AND minor_id = 0 AND name = N'MS_Description'",
              t=f"dbo.{table}"):
            _x(f"EXEC sys.sp_dropextendedproperty N'MS_Description', N'SCHEMA', N'dbo', N'TABLE', N'{table}'")
    _x("DROP PROCEDURE IF EXISTS dbo.usp_PurgeTimeSeries")
    for name in VIEWS:
        _x(f"DROP VIEW IF EXISTS dbo.[{name}]")
    for table, name, _ in FK_INDEXES:
        _x(f"DROP INDEX IF EXISTS [{name}] ON dbo.[{table}]")
    for table, name, _ in CHECKS:
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT IF EXISTS [{name}]")
    _x("DROP TRIGGER IF EXISTS dbo.trg_Incidents_NoDelete")
    for table, col, ref, ref_col in HISTORY_FKS:
        _set_fk_action(table, col, ref, ref_col, "CASCADE")
    for table, col, ref, _, ck_def in LOOKUP_FKS:
        _x(f"ALTER TABLE dbo.[{table}] DROP CONSTRAINT IF EXISTS [FK_{table}_{col}_{ref}]")
        if ck_def:
            _x(f"ALTER TABLE dbo.[{table}] WITH CHECK ADD CHECK ({ck_def})")
    _alter_columns([(t, c, "DATETIME") for t, c in _datetime_columns("datetime2")]
                   + [("Zones", "mode", "VARCHAR(20)")])
    _x("DROP TABLE dbo.IncidentTypes")
    for table in reversed(list(LOOKUPS)):
        _x(f"DROP TABLE dbo.[{table}]")
