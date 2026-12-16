from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.energy_saving import EnergySaving
from app.models.zone import Zone
from app.schemas.energy_saving import EnergySavingRead, EnergySavingAggregate
from app.schemas.common import PaginatedResponse
from app.core.security import require_admin, require_analyst, require_any_auth


router = APIRouter(prefix="/energy-savings", tags=["Економія енергії"])


@router.get("", response_model=PaginatedResponse[EnergySavingRead])
async def list_energy_savings(
    zone_id: int | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(EnergySaving).options(selectinload(EnergySaving.zone))

    if zone_id:
        query = query.where(EnergySaving.zone_id == zone_id)
    if from_date:
        query = query.where(EnergySaving.period_date >= from_date)
    if to_date:
        query = query.where(EnergySaving.period_date <= to_date)

    query = query.order_by(EnergySaving.period_date.desc())

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = [EnergySavingRead.model_validate(es) for es in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/aggregate", response_model=list[EnergySavingAggregate])
async def get_energy_savings_aggregate(
    zone_id: int | None = Query(None),
    from_date: date = Query(..., description="Початок періоду"),
    to_date: date = Query(..., description="Кінець періоду"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_analyst),
):
    query = (
        select(
            EnergySaving.zone_id,
            Zone.zone_name,
            func.sum(EnergySaving.actual_kwh).label("total_actual"),
            func.sum(EnergySaving.baseline_kwh).label("total_baseline"),
            func.sum(EnergySaving.co2_saved_kg).label("total_co2"),
            func.sum(EnergySaving.savings_kwh).label("total_savings"),
            func.count(EnergySaving.saving_id).label("days_count"),
        )
        .join(Zone, EnergySaving.zone_id == Zone.zone_id)
        .where(EnergySaving.period_date >= from_date)
        .where(EnergySaving.period_date <= to_date)
        .group_by(EnergySaving.zone_id, Zone.zone_name)
    )

    if zone_id:
        query = query.where(EnergySaving.zone_id == zone_id)

    result = await db.execute(query)

    aggregates = []
    for row in result:
        total_baseline = float(row.total_baseline) if row.total_baseline else 0
        total_savings = float(row.total_savings) if row.total_savings else 0
        avg_savings_pct = (total_savings / total_baseline * 100) if total_baseline > 0 else 0

        aggregates.append(
            EnergySavingAggregate(
                zone_id=row.zone_id,
                zone_name=row.zone_name,
                period_from=from_date,
                period_to=to_date,
                total_actual_kwh=float(row.total_actual) if row.total_actual else 0,
                total_baseline_kwh=total_baseline,
                total_savings_kwh=total_savings,
                total_co2_saved_kg=float(row.total_co2) if row.total_co2 else 0,
                avg_savings_percent=avg_savings_pct,
                days_count=row.days_count,
            )
        )

    return aggregates


@router.get("/summary")
async def energy_savings_summary(
    from_date: date = Query(..., description="Початок періоду"),
    to_date: date = Query(..., description="Кінець періоду"),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    query = select(
        func.sum(EnergySaving.actual_kwh).label("total_actual"),
        func.sum(EnergySaving.baseline_kwh).label("total_baseline"),
        func.sum(EnergySaving.co2_saved_kg).label("total_co2"),
        func.sum(EnergySaving.savings_kwh).label("total_savings"),
        func.count(EnergySaving.saving_id).label("days_count"),
    ).where(
        EnergySaving.period_date >= from_date,
        EnergySaving.period_date <= to_date,
    )

    result = await db.execute(query)
    row = result.one()

    total_baseline = float(row.total_baseline) if row.total_baseline else 0
    total_savings = float(row.total_savings) if row.total_savings else 0
    savings_pct = (total_savings / total_baseline * 100) if total_baseline > 0 else 0

    return {
        "period": {"from": from_date.isoformat(), "to": to_date.isoformat()},
        "total_actual_kwh": float(row.total_actual) if row.total_actual else 0,
        "total_baseline_kwh": total_baseline,
        "total_savings_kwh": total_savings,
        "savings_percent": savings_pct,
        "total_co2_saved_kg": float(row.total_co2) if row.total_co2 else 0,
        "days_with_data": row.days_count,
    }