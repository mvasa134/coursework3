import csv
import io
import json
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.controller import Controller
from app.models.luminaire import Luminaire
from app.models.zone import Zone


async def _fetch_luminaires_for_export(db: AsyncSession) -> List[Tuple[Luminaire, Controller, Zone]]:
    result = await db.execute(
        select(Luminaire, Controller, Zone)
        .join(Controller, Luminaire.controller_id == Controller.controller_id)
        .join(Zone, Controller.zone_id == Zone.zone_id)
        .order_by(Luminaire.luminaire_id)
    )
    return result.all()


def _luminaire_row(lum: Luminaire, ctrl: Controller, zone: Zone) -> List[Any]:
    return [
        lum.luminaire_id,
        ctrl.controller_id,
        ctrl.serial_number,
        zone.zone_name,
        lum.position_no,
        float(lum.latitude),
        float(lum.longitude),
        float(lum.rated_power_w),
        lum.current_brightness_pct,
        lum.state,
        lum.installed_at.isoformat() if lum.installed_at else "",
    ]


EXPORT_HEADERS = [
    "luminaire_id",
    "controller_id",
    "controller_serial",
    "zone_name",
    "position_no",
    "latitude",
    "longitude",
    "rated_power_w",
    "current_brightness_pct",
    "state",
    "installed_at",
]


def export_luminaires_csv(rows: List[Tuple[Luminaire, Controller, Zone]]) -> str:
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(EXPORT_HEADERS)
    for lum, ctrl, zone in rows:
        writer.writerow(_luminaire_row(lum, ctrl, zone))
    return output.getvalue()


def export_luminaires_xlsx(rows: List[Tuple[Luminaire, Controller, Zone]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Luminaires"

    header_font = Font(bold=True)
    for col_idx, header in enumerate(EXPORT_HEADERS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = header_font

    for row_idx, (lum, ctrl, zone) in enumerate(rows, start=2):
        for col_idx, value in enumerate(_luminaire_row(lum, ctrl, zone), start=1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def export_luminaires_geojson(rows: List[Tuple[Luminaire, Controller, Zone]]) -> Dict[str, Any]:
    features = []
    for lum, ctrl, zone in rows:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(lum.longitude), float(lum.latitude)],
                },
                "properties": {
                    "luminaire_id": lum.luminaire_id,
                    "controller_id": ctrl.controller_id,
                    "controller_serial": ctrl.serial_number,
                    "zone_name": zone.zone_name,
                    "position_no": lum.position_no,
                    "rated_power_w": float(lum.rated_power_w),
                    "current_brightness_pct": lum.current_brightness_pct,
                    "state": lum.state,
                    "installed_at": lum.installed_at.isoformat() if lum.installed_at else None,
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


def _num(raw: Any) -> float:
    if isinstance(raw, (int, float)):
        return float(raw)
    if raw is None or str(raw).strip() == "":
        raise ValueError("empty")
    return float(str(raw).strip().replace(" ", "").replace(",", "."))


def _parse_luminaire_row(row: Dict[str, Any], row_num: int) -> Dict[str, Any]:
    errors: List[str] = []
    norm = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    def get(key: str) -> Any:
        v = norm.get(key)
        return v.strip() if isinstance(v, str) else v
    controller_id = None
    controller_serial = get("controller_serial") or None
    if get("controller_id") not in (None, ""):
        try:
            controller_id = int(_num(get("controller_id")))
        except ValueError:
            errors.append(f"рядок {row_num}: controller_id має бути цілим числом")
    elif not controller_serial:
        errors.append(f"рядок {row_num}: потрібен controller_id або controller_serial")

    def parse(key: str, label: str, lo: float, hi: float, as_int: bool = False, required: bool = True):
        raw = get(key)
        if raw in (None, "") and not required:
            return None
        try:
            v = _num(raw)
            if as_int:
                if v != int(v):
                    raise ValueError
                v = int(v)
        except ValueError:
            errors.append(f"рядок {row_num}: {label} обов'язковий і має бути {'цілим ' if as_int else ''}числом")
            return None
        if not (lo <= v <= hi):
            errors.append(f"рядок {row_num}: {label} має бути в межах {lo:g}…{hi:g}")
        return v

    position_no = parse("position_no", "position_no", 1, 32767, as_int=True)
    latitude = parse("latitude", "latitude", -90, 90)
    longitude = parse("longitude", "longitude", -180, 180)
    rated_power_w = parse("rated_power_w", "rated_power_w", 0.1, 10000)
    phase = parse("phase", "phase", 1, 3, as_int=True, required=False)

    if errors:
        raise ValueError("; ".join(errors))

    return {
        "row_num": row_num,
        "controller_id": controller_id,
        "controller_serial": controller_serial,
        "position_no": position_no,
        "latitude": latitude,
        "longitude": longitude,
        "rated_power_w": rated_power_w,
        "phase": phase,
    }


def _collect(rows, parse_errors: List[str]) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    for row_num, row in rows:
        try:
            results.append(_parse_luminaire_row(row, row_num))
        except ValueError as exc:
            parse_errors.append(str(exc))
    return results


def decode_csv_bytes(raw: bytes) -> str:
    """CSV з Excel буває в UTF-8 з BOM або в Windows-1251."""
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Не вдалося визначити кодування файлу (очікується UTF-8 або Windows-1251)")


def import_luminaires_csv(content: str, parse_errors: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    parse_errors = parse_errors if parse_errors is not None else []
    sample = content[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(content), dialect=dialect)
    if not reader.fieldnames:
        raise ValueError("Порожній файл або відсутній рядок заголовків")
    return _collect(((n, r) for n, r in enumerate(reader, start=2) if any((v or "").strip() for v in r.values() if isinstance(v, str))), parse_errors)


def import_luminaires_xlsx(content: bytes, parse_errors: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    from openpyxl import load_workbook

    parse_errors = parse_errors if parse_errors is not None else []
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:
        raise ValueError("Файл не є коректною книгою Excel (.xlsx)")
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    header_row = next(rows_iter, None)
    if not header_row:
        raise ValueError("Порожній файл або відсутній рядок заголовків")
    headers = [str(h).strip() if h is not None else "" for h in header_row]

    def gen():
        for row_num, row in enumerate(rows_iter, start=2):
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in row):
                continue
            yield row_num, {headers[i]: row[i] for i in range(min(len(headers), len(row)))}

    result = _collect(gen(), parse_errors)
    wb.close()
    return result


async def create_luminaires_from_import(
    db: AsyncSession, parsed: List[Dict[str, Any]], current_user_id: Optional[int]
) -> Tuple[int, List[str]]:
    created = 0
    errors: List[str] = []

    seen: set = set()
    for data in parsed:
        idx = data.get("row_num", "?")
        if data.get("controller_id") is not None:
            ctrl = await db.get(Controller, data["controller_id"])
            ref = f"id={data['controller_id']}"
        else:
            ctrl = (await db.execute(
                select(Controller).where(Controller.serial_number == data["controller_serial"])
            )).scalar_one_or_none()
            ref = f"«{data['controller_serial']}»"
        if not ctrl:
            errors.append(f"рядок {idx}: контролер {ref} не знайдено")
            continue
        data["controller_id"] = ctrl.controller_id

        key = (ctrl.controller_id, data["position_no"])
        if key in seen:
            errors.append(f"рядок {idx}: позиція {data['position_no']} контролера {ref} повторюється у файлі")
            continue
        seen.add(key)

        existing = await db.execute(
            select(Luminaire).where(
                Luminaire.controller_id == data["controller_id"],
                Luminaire.position_no == data["position_no"],
            )
        )
        if existing.scalar_one_or_none():
            errors.append(
                f"рядок {idx}: світильник з position_no={data['position_no']} "
                f"вже існує на контролері {ref}"
            )
            continue

        lum = Luminaire(
            controller_id=data["controller_id"],
            position_no=data["position_no"],
            phase=int(data.get("phase") or (((data["position_no"] - 1) % 3) + 1)),
            latitude=data["latitude"],
            longitude=data["longitude"],
            rated_power_w=data["rated_power_w"],
            current_brightness_pct=0,
            state="normal",
        )
        db.add(lum)
        created += 1

    if created:
        await db.commit()

    return created, errors
