
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text

from app.db.session import SyncSessionLocal

OUT = Path(__file__).resolve().parent.parent / "docs" / "database.md"
GROUPS = [
    ("Мережа освітлення", ["Zones", "Controllers", "Luminaires", "Sensors"]),
    ("Часові ряди", ["Telemetry", "SensorEvents", "BrightnessCommands"]),
    ("Аварії та ремонт", ["Incidents", "WorkOrders", "Thresholds"]),
    ("Керування яскравістю", ["DimmingScenarios", "ScenarioRules", "ZoneScenarios", "EnergySavings"]),
    ("Користувачі та безпека", ["Users", "Roles", "UserTokens", "AuditLog"]),
    ("Сповіщення і звіти", ["NotificationChannels", "UserChannels", "Notifications", "Reports"]),
    ("Довідники", ["Severities", "IncidentTypes", "IncidentStatuses", "WorkOrderStatuses", "LuminaireStates", "ZoneModes"]),
]


def main() -> None:
    db = SyncSessionLocal()
    q = lambda sql: db.execute(text(sql)).fetchall()
    cols = defaultdict(list)
    for t, c, typ, ln, prec, scale, nullable, ident, comp in q("""
        SELECT t.name, c.name, ty.name, c.max_length, c.precision, c.scale, c.is_nullable, c.is_identity, c.is_computed
        FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id AND t.schema_id = SCHEMA_ID('dbo')
        JOIN sys.types ty ON ty.user_type_id = c.user_type_id
        WHERE t.name <> 'alembic_version' ORDER BY t.name, c.column_id"""):
        if typ in ("nvarchar", "nchar"):
            typ = f"{typ}({'max' if ln == -1 else ln // 2})"
        elif typ in ("varchar", "char", "varbinary"):
            typ = f"{typ}({'max' if ln == -1 else ln})"
        elif typ in ("decimal", "numeric"):
            typ = f"{typ}({prec},{scale})"
        elif typ == "datetime2":
            typ = f"datetime2({scale})"
        cols[t].append((c, typ, nullable, ident, comp))
    pk = {(t, c) for t, c in q("""
        SELECT t.name, COL_NAME(ic.object_id, ic.column_id) FROM sys.indexes i
        JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.tables t ON t.object_id = i.object_id WHERE i.is_primary_key = 1""")}
    fks = q("""
        SELECT OBJECT_NAME(fk.parent_object_id), COL_NAME(fkc.parent_object_id, fkc.parent_column_id),
               OBJECT_NAME(fk.referenced_object_id), COL_NAME(fkc.referenced_object_id, fkc.referenced_column_id),
               fk.delete_referential_action_desc, c.is_nullable
        FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
        JOIN sys.columns c ON c.object_id = fkc.parent_object_id AND c.column_id = fkc.parent_column_id
        ORDER BY 1, 2""")
    fk_of = {(t, c): (rt, rc, act) for t, c, rt, rc, act, _ in fks}
    uq = {(t, c) for t, c in q("""
        SELECT t.name, COL_NAME(ic.object_id, ic.column_id) FROM sys.indexes i
        JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.tables t ON t.object_id = i.object_id
        WHERE i.is_unique = 1 AND i.is_primary_key = 0
          AND (SELECT COUNT(*) FROM sys.index_columns x WHERE x.object_id = i.object_id AND x.index_id = i.index_id AND x.is_included_column = 0) = 1""")}
    checks = defaultdict(list)
    for t, name, d in q("SELECT OBJECT_NAME(parent_object_id), name, definition FROM sys.check_constraints ORDER BY 1, 2"):
        checks[t].append((name, d))
    idx = defaultdict(list)
    for t, name, uniq, keys in q("""
        SELECT t.name, i.name, i.is_unique, STRING_AGG(COL_NAME(ic.object_id, ic.column_id)
               + CASE WHEN ic.is_descending_key = 1 THEN ' DESC' ELSE '' END, ', ') WITHIN GROUP (ORDER BY ic.key_ordinal)
        FROM sys.indexes i JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 0
        JOIN sys.tables t ON t.object_id = i.object_id
        WHERE i.is_primary_key = 0 AND i.type > 0 GROUP BY t.name, i.name, i.is_unique ORDER BY 1, 2"""):
        idx[t].append((name, uniq, keys))
    desc = {t: d for t, d in q("""
        SELECT OBJECT_NAME(major_id), CAST(value AS NVARCHAR(400)) FROM sys.extended_properties
        WHERE name = N'MS_Description' AND minor_id = 0""")}
    views = q("SELECT name FROM sys.views ORDER BY name")
    procs = q("SELECT name FROM sys.procedures ORDER BY name")
    trigs = q("SELECT OBJECT_NAME(parent_id), name FROM sys.triggers ORDER BY 1")
    counts = dict(
        tables=len(cols), fks=len(fks), checks=sum(len(v) for v in checks.values()),
        idx=sum(len(v) for v in idx.values()),
    )

    out = ["# База даних LightDB", "",
           "> Файл згенеровано скриптом `scripts/db_docs.py` з фактичної схеми SQL Server — не редагуйте вручну.", "",
           f"**{counts['tables']} таблиць** · {counts['fks']} зовнішніх ключів · {counts['checks']} CHECK-обмежень · "
           f"{counts['idx']} індексів · {len(views)} представлень · {len(procs)} процедура · {len(trigs)} тригери", "",
           "## Принципи проєктування", "",
           "* **3НФ.** Кожен факт зберігається один раз: ієрархія «зона → ШУВО → світильник», довідники класифікаторів, "
           "зв’язки «багато-до-багатьох» через таблиці `ZoneScenarios`, `UserChannels`. Похідна економія "
           "`EnergySavings.savings_kwh` — обчислюваний стовпець (`baseline_kwh − actual_kwh`, PERSISTED).",
           "* **Свідома денормалізація** — лише `Luminaires.state` і `current_brightness_pct`: кеш останнього стану для карти, "
           "щоб не агрегувати телеметрію на кожен запит. Оновлюється в тій самій транзакції, що й аварія / команда.",
           "* **Цілісність — у БД, а не лише в коді:** FK на довідники, CHECK для фізичних діапазонів і узгодженості "
           "«статус ↔ дата» (вирішена аварія завжди має `resolved_at`, закритий наряд — `closed_at`).",
           "* **Історія незмінна:** журнал аварій і журнал аудиту захищені тригерами від видалення, а FK "
           "`Incidents → Luminaires → Controllers` мають дію `NO ACTION` (каскад не зітре історію).",
           "* **Час — UTC у `DATETIME2(3)`**; на клієнті переводиться в Europe/Kyiv.",
           "* **Часові ряди** (`Telemetry`, `SensorEvents`) мають індекси «об’єкт + час» під запити історії; "
           "старі записи видаляються пакетами процедурою `usp_PurgeTimeSeries` (ТЗ п. 4.5).", "",
           "## ER-діаграма", ""]

    rel_line = {"CASCADE": "каскад", "SET_NULL": "set null", "NO_ACTION": ""}
    for title, tables in GROUPS:
        group = set(tables)
        out += [f"### {title}", "", "```mermaid", "erDiagram"]
        shown = set(tables)
        for t, c, rt, rc, act, nullable in fks:
            if t in group or rt in group:
                shown |= {t, rt}
        for t in sorted(shown):
            if t not in cols:
                continue
            out.append(f"    {t} {{")
            for c, typ, nullable, ident, comp in cols[t]:
                if t not in group and (t, c) not in pk:
                    continue
                key = "PK" if (t, c) in pk else "FK" if (t, c) in fk_of else "UK" if (t, c) in uq else ""
                mtype = typ.split("(")[0]
                out.append(f"        {mtype} {c}{' ' + key if key else ''}")
            out.append("    }")
        for t, c, rt, rc, act, nullable in fks:
            if t in group or rt in group:
                card = "o|" if nullable else "||"
                label = c + (f" ({rel_line[act]})" if rel_line.get(act) else "")
                out.append(f'    {rt} {card}--o{{ {t} : "{label}"')
        out += ["```", ""]

    out += ["## Словник даних", ""]
    for title, tables in GROUPS:
        out += [f"### {title}", ""]
        for t in tables:
            if t not in cols:
                continue
            out += [f"#### `{t}`" + (f" — {desc[t]}" if t in desc else ""), "",
                    "| Колонка | Тип | NULL | Ключ / зв’язок |", "|---|---|---|---|"]
            for c, typ, nullable, ident, comp in cols[t]:
                notes = []
                if (t, c) in pk:
                    notes.append("PK" + (", IDENTITY" if ident else ""))
                if (t, c) in fk_of:
                    rt, rc, act = fk_of[(t, c)]
                    notes.append(f"FK → `{rt}.{rc}`" + ("" if act == "NO_ACTION" else f" ({act.replace('_', ' ')})"))
                if (t, c) in uq:
                    notes.append("UNIQUE")
                if comp:
                    notes.append("обчислюваний")
                out.append(f"| `{c}` | {typ} | {'так' if nullable else 'ні'} | {'; '.join(notes)} |")
            if checks.get(t):
                out += ["", "Обмеження: " + "; ".join(f"`{n}`: `{d}`" for n, d in checks[t])]
            if idx.get(t):
                out += ["", "Індекси: " + "; ".join(f"`{n}` ({'UNIQUE ' if u else ''}{k})" for n, u, k in idx[t])]
            out.append("")

    out += ["## Представлення, процедури, тригери", "",
            "| Об’єкт | Призначення |", "|---|---|",
            "| `vw_LuminaireStatus` | поточний стан світильників з вулицею та ШУВО |",
            "| `vw_OpenIncidents` | незакриті аварії: тип, критичність, місце, наряд, вік у хвилинах |",
            "| `vw_WorkOrderSummary` | наряд + кількість аварій (усього / відкритих), найвища критичність, тривалість |",
            "| `vw_ZoneEnergyMonthly` | помісячна економія кВт·год, % і CO₂ по зонах |",
            "| `usp_PurgeTimeSeries` | пакетне очищення `Telemetry` / `SensorEvents` старших за дату (білий список таблиць) |",
            "| `trg_Incidents_NoDelete` | забороняє видалення записів журналу аварій |",
            "| `trg_AuditLog_Immutable` | забороняє зміну та видалення журналу аудиту |", ""]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(out), encoding="utf-8")
    print(f"{OUT} — {counts}")


if __name__ == "__main__":
    main()
