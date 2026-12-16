from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.session import SyncSessionLocal
from app.models.report import Report
from app.models.energy_saving import EnergySaving
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.work_order import WorkOrder
from app.models.telemetry import Telemetry
from app.models.zone import Zone
from app.models.controller import Controller
from app.core.config import get_settings

settings = get_settings()

REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "reports")
os.makedirs(REPORTS_DIR, exist_ok=True)


_FONTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "fonts")
_FONT_CANDIDATES = [
    (os.path.join(_FONTS_DIR, "DejaVuSans.ttf"), os.path.join(_FONTS_DIR, "DejaVuSans-Bold.ttf")),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
]
_PDF_FONT: tuple[str, str] | None = None

STATE_UK = {"normal": "Норма", "alarm": "Аварія", "no_link": "Немає зв'язку", "maintenance": "Обслуговування", "off": "Вимкнено"}
WO_STATUS_UK = {"new": "Новий", "assigned": "Призначено", "in_progress": "У роботі", "verifying": "На перевірці", "closed": "Закрито", "cancelled": "Скасовано"}
SEVERITY_UK = {"critical": "Критична", "high": "Висока", "medium": "Середня", "low": "Низька"}
REPORT_TITLES_UK = {
    "energy_savings": "Економія електроенергії та CO₂",
    "incidents_summary": "Зведення по аваріях",
    "luminaire_status": "Стан світильників",
    "work_orders_summary": "Наряди на ремонт",
    "telemetry_summary": "Телеметрія (агрегована)",
}


def _register_pdf_fonts() -> tuple[str, str]:
    global _PDF_FONT
    if _PDF_FONT:
        return _PDF_FONT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for regular, bold in _FONT_CANDIDATES:
        if os.path.exists(regular) and os.path.exists(bold):
            pdfmetrics.registerFont(TTFont("AppSans", regular))
            pdfmetrics.registerFont(TTFont("AppSans-Bold", bold))
            pdfmetrics.registerFontFamily("AppSans", normal="AppSans", bold="AppSans-Bold",
                                          italic="AppSans", boldItalic="AppSans-Bold")
            _PDF_FONT = ("AppSans", "AppSans-Bold")
            return _PDF_FONT
    raise RuntimeError(
        "Не знайдено шрифт із кирилицею для PDF. Покладіть DejaVuSans.ttf та DejaVuSans-Bold.ttf у app/assets/fonts/"
    )


def _get_db() -> Session:
    return SyncSessionLocal()


def _file_name(report_id: int, report_type: str, file_format: str) -> str:
    ext = "pdf" if file_format == "PDF" else "xlsx"
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    return f"report_{report_id}_{report_type}_{ts}.{ext}"


def _file_path(report_id: int, report_type: str, file_format: str) -> str:
    return os.path.join(REPORTS_DIR, _file_name(report_id, report_type, file_format))


def _day_start(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def _fetch_energy_savings(db: Session, period_from: date, period_to: date, zone_id: Optional[int] = None):
    q = select(EnergySaving).where(
        EnergySaving.period_date >= period_from,
        EnergySaving.period_date <= period_to,
    )
    if zone_id:
        q = q.where(EnergySaving.zone_id == zone_id)
    q = q.order_by(EnergySaving.period_date, EnergySaving.zone_id)
    rows = db.execute(q).scalars().all()

    zone_q = select(
        Zone.zone_name,
        func.sum(EnergySaving.actual_kwh).label("actual"),
        func.sum(EnergySaving.baseline_kwh).label("baseline"),
        func.sum(EnergySaving.savings_kwh).label("savings"),
        func.sum(EnergySaving.co2_saved_kg).label("co2"),
        func.count(EnergySaving.saving_id).label("days"),
    ).join(EnergySaving, EnergySaving.zone_id == Zone.zone_id).where(
        EnergySaving.period_date >= period_from,
        EnergySaving.period_date <= period_to,
    ).group_by(Zone.zone_name)
    if zone_id:
        zone_q = zone_q.where(Zone.zone_id == zone_id)
    zone_rows = db.execute(zone_q).all()

    total_actual = sum(float(r.actual_kwh or 0) for r in rows)
    total_baseline = sum(float(r.baseline_kwh or 0) for r in rows)
    total_savings = sum(float(r.savings_kwh or 0) for r in rows)
    total_co2 = sum(float(r.co2_saved_kg or 0) for r in rows)

    return {
        "rows": rows,
        "zone_rows": zone_rows,
        "total_actual": total_actual,
        "total_baseline": total_baseline,
        "total_savings": total_savings,
        "total_co2": total_co2,
        "savings_pct": (total_savings / total_baseline * 100) if total_baseline > 0 else 0,
    }


def _fetch_incidents(db: Session, period_from: date, period_to: date):
    q = select(Incident).where(
        Incident.detected_at >= _day_start(period_from),
        Incident.detected_at < _day_start(period_to) + timedelta(days=1),
    ).order_by(Incident.detected_at.desc())
    rows = db.execute(q).scalars().all()

    by_status = {}
    by_severity = {}
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1
        by_severity[r.severity] = by_severity.get(r.severity, 0) + 1

    return {
        "rows": rows,
        "by_status": by_status,
        "by_severity": by_severity,
        "total": len(rows),
    }


def _fetch_luminaire_status(db: Session):
    q = select(Luminaire).options(
        __import__("sqlalchemy.orm", fromlist=["selectinload"]).selectinload(Luminaire.controller)
    )
    rows = db.execute(q).scalars().all()

    by_state = {}
    by_controller = {}
    for r in rows:
        by_state[r.state] = by_state.get(r.state, 0) + 1
        ctrl = r.controller
        cname = ctrl.serial_number if ctrl else "Невідомо"
        by_controller[cname] = by_controller.get(cname, 0) + 1

    return {
        "rows": rows,
        "by_state": by_state,
        "by_controller": by_controller,
        "total": len(rows),
    }


def _wo_incidents_text(wo: WorkOrder) -> str:
    ids = wo.incident_ids
    return ", ".join(map(str, ids)) if ids else "—"


def _fetch_work_orders(db: Session, period_from: date, period_to: date):
    q = select(WorkOrder).where(
        WorkOrder.created_at >= _day_start(period_from),
        WorkOrder.created_at < _day_start(period_to) + timedelta(days=1),
    ).order_by(WorkOrder.created_at.desc())
    rows = db.execute(q).scalars().all()

    by_status = {}
    for r in rows:
        by_status[r.status] = by_status.get(r.status, 0) + 1

    return {
        "rows": rows,
        "by_status": by_status,
        "total": len(rows),
    }


def _fetch_telemetry(db: Session, period_from: date, period_to: date):
    q = select(
        Telemetry.luminaire_id,
        func.avg(Telemetry.voltage_v).label("avg_voltage"),
        func.avg(Telemetry.current_a).label("avg_current"),
        func.avg(Telemetry.power_w).label("avg_power"),
        func.avg(Telemetry.brightness_pct).label("avg_brightness"),
        func.avg(Telemetry.temperature_c).label("avg_temperature"),
        func.count(Telemetry.telemetry_id).label("records"),
    ).where(
        Telemetry.measured_at >= _day_start(period_from),
        Telemetry.measured_at < _day_start(period_to) + timedelta(days=1),
    ).group_by(Telemetry.luminaire_id).order_by(Telemetry.luminaire_id)
    rows = db.execute(q).all()

    return {
        "rows": rows,
        "total": len(rows),
    }


def _generate_pdf(report_id: int, report_type: str, period_from: date, period_to: date, user_id: int) -> str:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether,
    )
    from xml.sax.saxutils import escape as _xml_escape
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.lib.units import cm

    FONT, FONT_BOLD = _register_pdf_fonts()

    cell_style = ParagraphStyle("Cell", fontName=FONT, fontSize=8, leading=10)

    def _tbl(data, **kw):
        data = [
            row if i == 0 else [
                Paragraph(_xml_escape(c), cell_style)
                if isinstance(c, str) and kw.get("colWidths") and len(c) * 4.6 > kw["colWidths"][j] - 8
                else c
                for j, c in enumerate(row)
            ]
            for i, row in enumerate(data)
        ]
        t = Table(data, **kw)
        t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), FONT)]))
        return t

    db = _get_db()
    path = _file_path(report_id, report_type, "PDF")

    try:
        doc = SimpleDocTemplate(
            path,
            pagesize=A4,
            title=f"Звіт {report_type} ({period_from} — {period_to})",
            author="Система керування вуличним освітленням",
        )
        styles = getSampleStyleSheet()
        for _st in styles.byName.values():
            if hasattr(_st, "fontName"):
                _st.fontName = FONT_BOLD if "Bold" in _st.fontName else FONT
                _st.bulletFontName = FONT
        title_style = ParagraphStyle("Title", parent=styles["Title"], fontSize=16, spaceAfter=12)
        h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=13, spaceBefore=10, spaceAfter=6)
        normal = styles["Normal"]

        story = []
        story.append(Paragraph(f"Звіт: {REPORT_TITLES_UK.get(report_type, report_type)}", title_style))
        story.append(Paragraph(f"Період: {period_from} — {period_to}", normal))
        story.append(Paragraph(f"Сформовано: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC", normal))
        story.append(Spacer(1, 12))

        if report_type == "energy_savings":
            data = _fetch_energy_savings(db, period_from, period_to)
            story.append(Paragraph("Загальні показники", h2))
            story.append(_tbl([
                ["Фактичне споживання, кВт·год", f"{data['total_actual']:.2f}"],
                ["Базова лінія, кВт·год", f"{data['total_baseline']:.2f}"],
                ["Економія, кВт·год", f"{data['total_savings']:.2f}"],
                ["Економія, %", f"{data['savings_pct']:.1f}%"],
                ["Зменшення CO₂, кг", f"{data['total_co2']:.2f}"],
            ], colWidths=[7*cm, 3*cm]))
            story.append(Spacer(1, 10))

            story.append(Paragraph("По зонах", h2))
            zone_data = [["Зона", "Факт, кВт·год", "База, кВт·год", "Економія", "CO₂, кг", "Днів"]]
            for zr in data["zone_rows"]:
                zone_data.append([
                    zr.zone_name,
                    f"{float(zr.actual or 0):.2f}",
                    f"{float(zr.baseline or 0):.2f}",
                    f"{float(zr.savings or 0):.2f}",
                    f"{float(zr.co2 or 0):.2f}",
                    str(zr.days),
                ])
            t = _tbl(zone_data, colWidths=[5*cm, 2.5*cm, 2.5*cm, 2*cm, 1.8*cm, 1.2*cm])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]))
            story.append(t)
            story.append(Spacer(1, 12))

            if data["zone_rows"]:
                drawing = Drawing(400, 200)
                bc = VerticalBarChart()
                bc.x = 50
                bc.y = 50
                bc.height = 120
                bc.width = 300
                bc.data = [[float(zr.savings or 0) for zr in data["zone_rows"]]]
                bc.categoryAxis.categoryNames = [zr.zone_name[:14] for zr in data["zone_rows"]]
                bc.categoryAxis.labels.fontName = FONT
                bc.valueAxis.labels.fontName = FONT
                bc.categoryAxis.labels.boxAnchor = 'ne'
                bc.categoryAxis.labels.dx = 8
                bc.categoryAxis.labels.dy = -2
                bc.categoryAxis.labels.angle = 45
                bc.valueAxis.valueMin = 0
                bc.bars[0].fillColor = colors.HexColor("#14866d")
                drawing.add(bc)
                story.append(KeepTogether([Paragraph("Економія по зонах (кВт·год)", h2), drawing]))

            by_day: dict = {}
            for r in data["rows"]:
                a, b = by_day.get(r.period_date, (0.0, 0.0))
                by_day[r.period_date] = (a + float(r.actual_kwh or 0), b + float(r.baseline_kwh or 0))
            if by_day:
                days = sorted(by_day)
                drawing2 = Drawing(460, 220)
                lc = VerticalBarChart()
                lc.x, lc.y, lc.height, lc.width = 45, 50, 140, 390
                lc.data = [[by_day[d][1] for d in days], [by_day[d][0] for d in days]]
                step = max(1, len(days) // 12)
                lc.categoryAxis.categoryNames = [d.strftime("%d.%m") if i % step == 0 else "" for i, d in enumerate(days)]
                lc.categoryAxis.labels.fontName = FONT
                lc.categoryAxis.labels.angle = 45
                lc.categoryAxis.labels.boxAnchor = "ne"
                lc.valueAxis.labels.fontName = FONT
                lc.valueAxis.valueMin = 0
                lc.bars[0].fillColor = colors.HexColor("#9ca3af")
                lc.bars[1].fillColor = colors.HexColor("#14866d")
                drawing2.add(lc)
                from reportlab.graphics.charts.legends import Legend
                lg = Legend()
                lg.x, lg.y = 60, 215
                lg.fontName = FONT
                lg.columnMaximum = 1
                lg.alignment = "right"
                lg.colorNamePairs = [(colors.HexColor("#9ca3af"), "Базове (100 %)"), (colors.HexColor("#14866d"), "Фактичне")]
                drawing2.add(lg)
                story.append(KeepTogether([Paragraph("Споживання за днями (кВт·год)", h2), drawing2]))

        elif report_type == "incidents_summary":
            data = _fetch_incidents(db, period_from, period_to)
            story.append(Paragraph("Загальна статистика", h2))
            story.append(_tbl([
                ["Всього аварій", str(data["total"])],
                ["Відкриті", str(data["by_status"].get("open", 0))],
                ["В роботі", str(data["by_status"].get("in_progress", 0))],
                ["На перевірці телеметрією", str(data["by_status"].get("verifying", 0))],
                ["Вирішені", str(data["by_status"].get("resolved", 0))],
            ], colWidths=[6*cm, 3*cm]))
            story.append(Spacer(1, 10))

            story.append(Paragraph("По критичності", h2))
            sev_data = [["Критичність", "Кількість"]]
            for sev in ["critical", "high", "medium", "low"]:
                sev_data.append([SEVERITY_UK.get(sev, sev), str(data["by_severity"].get(sev, 0))])
            t = _tbl(sev_data, colWidths=[6*cm, 3*cm])
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]))
            story.append(t)
            story.append(Spacer(1, 12))

            if any(data["by_severity"].values()):
                drawing = Drawing(300, 200)
                pie = Pie()
                pie.x = 50
                pie.y = 50
                pie.width = 200
                pie.height = 150
                sev_keys = [k for k in ["critical", "high", "medium", "low"] if data["by_severity"].get(k, 0)]
                sev_colors = {"critical": "#c93a3a", "high": "#b7791f", "medium": "#2563eb", "low": "#14866d"}
                pie.data = [data["by_severity"][k] for k in sev_keys]
                pie.slices.fontName = FONT
                pie.labels = [f"{SEVERITY_UK[k]}: {data['by_severity'][k]}" for k in sev_keys]
                pie.slices.strokeWidth = 0.5
                for i, k in enumerate(sev_keys):
                    pie.slices[i].fillColor = colors.HexColor(sev_colors[k])
                drawing.add(pie)
                story.append(KeepTogether([Paragraph("Розподіл аварій за критичністю", h2), drawing]))

        elif report_type == "luminaire_status":
            data = _fetch_luminaire_status(db)
            story.append(Paragraph("Загальна статистика", h2))
            story.append(_tbl([
                ["Всього світильників", str(data["total"])],
            ] + [[STATE_UK.get(k, k), str(v)] for k, v in data["by_state"].items()], colWidths=[6*cm, 3*cm]))
            story.append(Spacer(1, 10))

            story.append(Paragraph("По ШУВО (контролерах)", h2))
            ctrl_data = [["Контролер", "Кількість"]]
            for cname, cnt in data["by_controller"].items():
                ctrl_data.append([cname, str(cnt)])
            t = _tbl(ctrl_data, colWidths=[6*cm, 3*cm])
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]))
            story.append(t)

        elif report_type == "work_orders_summary":
            data = _fetch_work_orders(db, period_from, period_to)
            story.append(Paragraph("Загальна статистика", h2))
            story.append(_tbl([
                ["Всього нарядів", str(data["total"])],
            ] + [[WO_STATUS_UK.get(k, k), str(v)] for k, v in data["by_status"].items()], colWidths=[6*cm, 3*cm]))
            story.append(Spacer(1, 10))

            story.append(Paragraph("Список нарядів", h2))
            wo_data = [["ID", "Аварії", "Інженер", "Статус", "Створено"]]
            for r in data["rows"][:50]:
                wo_data.append([
                    str(r.work_order_id),
                    Paragraph(_wo_incidents_text(r), styles["Normal"]) if len(r.incident_ids) > 3 else _wo_incidents_text(r),
                    str(r.assigned_to or "—"),
                    WO_STATUS_UK.get(r.status, r.status),
                    r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else "—",
                ])
            t = _tbl(wo_data, colWidths=[1.5*cm, 2*cm, 2*cm, 2.5*cm, 3*cm], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
            ]))
            story.append(t)

        elif report_type == "telemetry_summary":
            data = _fetch_telemetry(db, period_from, period_to)
            story.append(Paragraph("Агрегована телеметрія по світильникам", h2))
            hdr = ParagraphStyle("Hdr", fontName=FONT_BOLD, fontSize=7, leading=8, textColor=colors.whitesmoke)
            tel_data = [[Paragraph(h, hdr) for h in ["Світ. ID", "Напруга, В", "Струм, А", "Потужність, Вт", "Яскравість, %", "Температура, °C", "Записів"]]]
            for r in data["rows"][:100]:
                tel_data.append([
                    str(r.luminaire_id),
                    f"{float(r.avg_voltage or 0):.2f}",
                    f"{float(r.avg_current or 0):.3f}",
                    f"{float(r.avg_power or 0):.2f}",
                    f"{float(r.avg_brightness or 0):.1f}",
                    f"{float(r.avg_temperature or 0):.1f}" if r.avg_temperature is not None else "—",
                    str(r.records),
                ])
            t = _tbl(tel_data, colWidths=[1.5*cm, 2.2*cm, 2*cm, 2.2*cm, 2.2*cm, 2.2*cm, 1.5*cm], repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.grey),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
            ]))
            story.append(t)

        doc.build(story)
        return path

    finally:
        db.close()


def _generate_xlsx(report_id: int, report_type: str, period_from: date, period_to: date, user_id: int) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.chart import BarChart, PieChart, Reference
    from openpyxl.chart.label import DataLabelList
    from openpyxl.utils import get_column_letter

    db = _get_db()
    path = _file_path(report_id, report_type, "Excel")

    try:
        wb = Workbook()

        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="1F4E78")
        title_font = Font(bold=True, size=14)

        def style_header(ws, row, ncols):
            for c in range(1, ncols + 1):
                cell = ws.cell(row=row, column=c)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = Alignment(horizontal="center", vertical="center")

        if report_type == "energy_savings":
            data = _fetch_energy_savings(db, period_from, period_to)

            ws = wb.active
            ws.title = "Економія енергії"
            ws["A1"] = f"Звіт: Економія енергії ({period_from} — {period_to})"
            ws["A1"].font = title_font

            row = 3
            ws.cell(row=row, column=1, value="Загальні показники").font = Font(bold=True, size=12)
            row += 1
            summary = [
                ("Фактичне споживання, кВт·год", data["total_actual"]),
                ("Базова лінія, кВт·год", data["total_baseline"]),
                ("Економія, кВт·год", data["total_savings"]),
                ("Економія, %", data["savings_pct"]),
                ("Зменшення CO₂, кг", data["total_co2"]),
            ]
            for label, val in summary:
                ws.cell(row=row, column=1, value=label)
                ws.cell(row=row, column=2, value=round(val, 2))
                row += 1
            row += 1

            ws.cell(row=row, column=1, value="По зонах").font = Font(bold=True, size=12)
            row += 1
            headers = ["Зона", "Факт, кВт·год", "База, кВт·год", "Економія, кВт·год", "CO₂, кг", "Днів"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            start_data = row
            for zr in data["zone_rows"]:
                ws.cell(row=row, column=1, value=zr.zone_name)
                ws.cell(row=row, column=2, value=round(float(zr.actual or 0), 2))
                ws.cell(row=row, column=3, value=round(float(zr.baseline or 0), 2))
                ws.cell(row=row, column=4, value=round(float(zr.savings or 0), 2))
                ws.cell(row=row, column=5, value=round(float(zr.co2 or 0), 2))
                ws.cell(row=row, column=6, value=zr.days)
                row += 1
            end_data = row - 1

            if data["zone_rows"]:
                chart = BarChart()
                chart.type = "col"
                chart.title = "Економія по зонах (кВт·год)"
                chart.y_axis.title = "кВт·год"
                chart.x_axis.title = "Зона"
                data_ref = Reference(ws, min_col=4, min_row=start_data - 1, max_row=end_data)
                cats_ref = Reference(ws, min_col=1, min_row=start_data, max_row=end_data)
                chart.add_data(data_ref, titles_from_data=True)
                chart.set_categories(cats_ref)
                chart.height = 10
                chart.width = 20
                ws.add_chart(chart, f"A{row + 2}")

        elif report_type == "incidents_summary":
            data = _fetch_incidents(db, period_from, period_to)

            ws = wb.active
            ws.title = "Аварії"
            ws["A1"] = f"Звіт: Аварії ({period_from} — {period_to})"
            ws["A1"].font = title_font

            row = 3
            ws.cell(row=row, column=1, value="Загальна статистика").font = Font(bold=True, size=12)
            row += 1
            stats = [
                ("Всього аварій", data["total"]),
                ("Відкриті", data["by_status"].get("open", 0)),
                ("В роботі", data["by_status"].get("in_progress", 0)),
                ("На перевірці телеметрією", data["by_status"].get("verifying", 0)),
                ("Вирішені", data["by_status"].get("resolved", 0)),
            ]
            for label, val in stats:
                ws.cell(row=row, column=1, value=label)
                ws.cell(row=row, column=2, value=val)
                row += 1
            row += 1

            ws.cell(row=row, column=1, value="По критичності").font = Font(bold=True, size=12)
            row += 1
            headers = ["Критичність", "Кількість"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            start_data = row
            for sev in ["critical", "high", "medium", "low"]:
                ws.cell(row=row, column=1, value=sev)
                ws.cell(row=row, column=2, value=data["by_severity"].get(sev, 0))
                row += 1
            end_data = row - 1

            if any(data["by_severity"].values()):
                chart = PieChart()
                chart.title = "Розподіл аварії по критичності"
                data_ref = Reference(ws, min_col=2, min_row=start_data - 1, max_row=end_data)
                cats_ref = Reference(ws, min_col=1, min_row=start_data, max_row=end_data)
                chart.add_data(data_ref, titles_from_data=True)
                chart.set_categories(cats_ref)
                chart.height = 10
                chart.width = 15
                ws.add_chart(chart, f"A{row + 2}")

        elif report_type == "luminaire_status":
            data = _fetch_luminaire_status(db)

            ws = wb.active
            ws.title = "Стан світильників"
            ws["A1"] = "Звіт: Стан світильників"
            ws["A1"].font = title_font

            row = 3
            ws.cell(row=row, column=1, value="Загальна статистика").font = Font(bold=True, size=12)
            row += 1
            ws.cell(row=row, column=1, value="Всього світильників")
            ws.cell(row=row, column=2, value=data["total"])
            row += 2

            ws.cell(row=row, column=1, value="По станах").font = Font(bold=True, size=12)
            row += 1
            headers = ["Стан", "Кількість"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            start_data = row
            for state, cnt in data["by_state"].items():
                ws.cell(row=row, column=1, value=state)
                ws.cell(row=row, column=2, value=cnt)
                row += 1
            end_data = row - 1

            chart = BarChart()
            chart.type = "col"
            chart.title = "Світильники по станах"
            chart.y_axis.title = "Кількість"
            data_ref = Reference(ws, min_col=2, min_row=start_data - 1, max_row=end_data)
            cats_ref = Reference(ws, min_col=1, min_row=start_data, max_row=end_data)
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)
            chart.height = 10
            chart.width = 15
            ws.add_chart(chart, f"A{row + 2}")

        elif report_type == "work_orders_summary":
            data = _fetch_work_orders(db, period_from, period_to)

            ws = wb.active
            ws.title = "Наряди"
            ws["A1"] = f"Звіт: Наряди на ремонт ({period_from} — {period_to})"
            ws["A1"].font = title_font

            row = 3
            ws.cell(row=row, column=1, value="Загальна статистика").font = Font(bold=True, size=12)
            row += 1
            ws.cell(row=row, column=1, value="Всього нарядів")
            ws.cell(row=row, column=2, value=data["total"])
            row += 2

            ws.cell(row=row, column=1, value="По статусах").font = Font(bold=True, size=12)
            row += 1
            headers = ["Статус", "Кількість"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            start_data = row
            for st, cnt in data["by_status"].items():
                ws.cell(row=row, column=1, value=st)
                ws.cell(row=row, column=2, value=cnt)
                row += 1
            end_data = row - 1

            row += 1
            ws.cell(row=row, column=1, value="Список нарядів").font = Font(bold=True, size=12)
            row += 1
            headers = ["ID", "Аварії", "Інженер ID", "Статус", "Створено"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            for r in data["rows"][:200]:
                ws.cell(row=row, column=1, value=r.work_order_id)
                ws.cell(row=row, column=2, value=_wo_incidents_text(r))
                ws.cell(row=row, column=3, value=r.assigned_to)
                ws.cell(row=row, column=4, value=r.status)
                ws.cell(row=row, column=5, value=r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else None)
                row += 1

        elif report_type == "telemetry_summary":
            data = _fetch_telemetry(db, period_from, period_to)

            ws = wb.active
            ws.title = "Телеметрія"
            ws["A1"] = f"Звіт: Телеметрія ({period_from} — {period_to})"
            ws["A1"].font = title_font

            row = 3
            headers = ["Світ. ID", "Сер. напруга, В", "Сер. струм, А", "Сер. потужність, Вт", "Сер. яскравість, %", "Сер. температура, °C", "Записів"]
            for c, h in enumerate(headers, 1):
                ws.cell(row=row, column=c, value=h)
            style_header(ws, row, len(headers))
            row += 1
            for r in data["rows"][:500]:
                ws.cell(row=row, column=1, value=r.luminaire_id)
                ws.cell(row=row, column=2, value=round(float(r.avg_voltage or 0), 2))
                ws.cell(row=row, column=3, value=round(float(r.avg_current or 0), 3))
                ws.cell(row=row, column=4, value=round(float(r.avg_power or 0), 2))
                ws.cell(row=row, column=5, value=round(float(r.avg_brightness or 0), 1))
                ws.cell(row=row, column=6, value=round(float(r.avg_temperature or 0), 1) if r.avg_temperature is not None else None)
                ws.cell(row=row, column=7, value=r.records)
                row += 1

        for column_cells in ws.columns:
            max_len = 0
            column = column_cells[0].column_letter
            for cell in column_cells:
                try:
                    if len(str(cell.value or "")) > max_len:
                        max_len = len(str(cell.value))
                except Exception:
                    pass
            ws.column_dimensions[column].width = min(max(max_len + 2, 8), 40)

        wb.save(path)
        return path

    finally:
        db.close()


def generate_report_file(
    report_id: int,
    report_type: str,
    period_from: date,
    period_to: date,
    file_format: str,
    user_id: int,
) -> str:
    """Генерувати файл звіту та повернути шлях до нього."""
    if file_format not in ("PDF", "Excel"):
        raise ValueError(f"Непідтримуваний формат: {file_format}")
    if file_format == "PDF":
        return _generate_pdf(report_id, report_type, period_from, period_to, user_id)
    return _generate_xlsx(report_id, report_type, period_from, period_to, user_id)