from datetime import datetime, timezone
from fastapi.concurrency import run_in_threadpool
import structlog
from app.services.diagnostics import check_telemetry_thresholds, resolve_incident_if_recovered
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.api.filters import by_luminaire, by_controller
from app.models.telemetry import Telemetry
from app.models.luminaire import Luminaire
from app.models.controller import Controller
from app.schemas.telemetry import TelemetryCreate, TelemetryRead, TelemetryBulkCreate
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth


logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/telemetry", tags=["Телеметрія"])


def _naive_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.utcnow()
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


async def _diagnose(records: list[Telemetry]) -> None:
    def run():
        for r in records:
            try:
                check_telemetry_thresholds(r)
                resolve_incident_if_recovered(r.luminaire_id, telemetry=r)
            except Exception as exc:
                logger.error("rest_telemetry_diagnostics_failed", luminaire_id=r.luminaire_id, error=str(exc))
    await run_in_threadpool(run)


@router.post("", response_model=TelemetryRead, status_code=status.HTTP_201_CREATED)
async def create_telemetry(
    telemetry_data: TelemetryCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    lum_result = await db.execute(
        select(Luminaire).where(Luminaire.luminaire_id == telemetry_data.luminaire_id)
    )
    if not lum_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Світильник не знайдено")

    telemetry = Telemetry(
        **telemetry_data.model_dump(exclude={"measured_at"}),
        measured_at=_naive_utc(telemetry_data.measured_at),
    )
    db.add(telemetry)
    await db.commit()
    await db.refresh(telemetry)
    await _diagnose([telemetry])
    return TelemetryRead.model_validate(telemetry)


@router.post("/bulk", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def create_telemetry_bulk(
    bulk_data: TelemetryBulkCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    luminaire_ids = set(item.luminaire_id for item in bulk_data.items)
    result = await db.execute(
        select(Luminaire.luminaire_id).where(Luminaire.luminaire_id.in_(luminaire_ids))
    )
    existing_ids = set(row[0] for row in result)
    missing = luminaire_ids - existing_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"Світильники не знайдено: {missing}")

    objects = []
    for item in bulk_data.items:
        objects.append(
            Telemetry(
                **item.model_dump(exclude={"measured_at"}),
                measured_at=_naive_utc(item.measured_at),
            )
        )

    db.add_all(objects)
    await db.commit()
    latest: dict[int, Telemetry] = {}
    for o in objects:
        if o.luminaire_id not in latest or o.measured_at >= latest[o.luminaire_id].measured_at:
            latest[o.luminaire_id] = o
    await _diagnose(list(latest.values()))

    return MessageResponse(message=f"Створено {len(objects)} записів телеметрії")


@router.get("", response_model=PaginatedResponse[TelemetryRead])
async def list_telemetry(
    luminaire_id: int | None = Query(None),
    from_time: datetime | None = Query(None, description="Початок періоду (ISO 8601)"),
    to_time: datetime | None = Query(None, description="Кінець періоду (ISO 8601)"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Telemetry).options(selectinload(Telemetry.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone))

    query = by_luminaire(query, Telemetry.luminaire_id, controller_serial, zone_name)
    if luminaire_id:
        query = query.where(Telemetry.luminaire_id == luminaire_id)
    if from_time:
        query = query.where(Telemetry.measured_at >= from_time)
    if to_time:
        query = query.where(Telemetry.measured_at <= to_time)

    query = query.order_by(desc(Telemetry.measured_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for t in result.scalars().all():
        tel_read = TelemetryRead.model_validate(t)
        tel_read.controller_serial = t.luminaire.controller.serial_number if t.luminaire and t.luminaire.controller else None
        tel_read.zone_name = t.luminaire.controller.zone.zone_name if t.luminaire and t.luminaire.controller and t.luminaire.controller.zone else None
        items.append(tel_read)

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/latest/{luminaire_id}", response_model=TelemetryRead | None)
async def get_latest_telemetry(
    luminaire_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    lum_result = await db.execute(
        select(Luminaire).where(Luminaire.luminaire_id == luminaire_id)
    )
    if not lum_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Світильник не знайдено")

    result = await db.execute(
        select(Telemetry)
        .options(selectinload(Telemetry.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone))
        .where(Telemetry.luminaire_id == luminaire_id)
        .order_by(desc(Telemetry.measured_at))
        .limit(1)
    )
    telemetry = result.scalar_one_or_none()
    if telemetry:
        tel_read = TelemetryRead.model_validate(telemetry)
        tel_read.controller_serial = telemetry.luminaire.controller.serial_number if telemetry.luminaire and telemetry.luminaire.controller else None
        tel_read.zone_name = telemetry.luminaire.controller.zone.zone_name if telemetry.luminaire and telemetry.luminaire.controller and telemetry.luminaire.controller.zone else None
        return tel_read
    return None


@router.get("/stats/{luminaire_id}")
async def get_telemetry_stats(
    luminaire_id: int,
    from_time: datetime | None = Query(None),
    to_time: datetime | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    from sqlalchemy import func

    lum_result = await db.execute(
        select(Luminaire).where(Luminaire.luminaire_id == luminaire_id)
    )
    if not lum_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Світильник не знайдено")

    query = select(
        func.avg(Telemetry.power_w).label("avg_power"),
        func.min(Telemetry.power_w).label("min_power"),
        func.max(Telemetry.power_w).label("max_power"),
        func.avg(Telemetry.voltage_v).label("avg_voltage"),
        func.min(Telemetry.voltage_v).label("min_voltage"),
        func.max(Telemetry.voltage_v).label("max_voltage"),
        func.avg(Telemetry.current_a).label("avg_current"),
        func.count(Telemetry.telemetry_id).label("count"),
    ).where(Telemetry.luminaire_id == luminaire_id)

    if from_time:
        query = query.where(Telemetry.measured_at >= from_time)
    if to_time:
        query = query.where(Telemetry.measured_at <= to_time)

    result = await db.execute(query)
    row = result.one()

    return {
        "luminaire_id": luminaire_id,
        "period": {"from": from_time, "to": to_time},
        "avg_power_w": float(row.avg_power) if row.avg_power else None,
        "min_power_w": float(row.min_power) if row.min_power else None,
        "max_power_w": float(row.max_power) if row.max_power else None,
        "avg_voltage_v": float(row.avg_voltage) if row.avg_voltage else None,
        "min_voltage_v": float(row.min_voltage) if row.min_voltage else None,
        "max_voltage_v": float(row.max_voltage) if row.max_voltage else None,
        "avg_current_a": float(row.avg_current) if row.avg_current else None,
        "records_count": row.count,
    }