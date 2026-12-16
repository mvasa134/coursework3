from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.sensor_event import SensorEvent
from app.models.sensor import Sensor
from app.schemas.sensor_event import SensorEventCreate, SensorEventRead
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth


router = APIRouter(prefix="/sensor-events", tags=["Події датчиків"])


@router.post("", response_model=SensorEventRead, status_code=status.HTTP_201_CREATED)
async def create_sensor_event(
    event_data: SensorEventCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    sensor_result = await db.execute(
        select(Sensor).where(Sensor.sensor_id == event_data.sensor_id)
    )
    if not sensor_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Датчик не знайдено")

    recorded_at = event_data.recorded_at or datetime.now(timezone.utc)
    event = SensorEvent(
        **event_data.model_dump(exclude={"recorded_at"}),
        recorded_at=recorded_at,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return SensorEventRead.model_validate(event)


@router.post("/bulk", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def create_sensor_events_bulk(
    events: list[SensorEventCreate],
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    if not events:
        raise HTTPException(status_code=400, detail="Список подій порожній")

    sensor_ids = set(e.sensor_id for e in events)
    result = await db.execute(select(Sensor.sensor_id).where(Sensor.sensor_id.in_(sensor_ids)))
    existing_ids = set(row[0] for row in result)
    missing = sensor_ids - existing_ids
    if missing:
        raise HTTPException(status_code=400, detail=f"Датчики не знайдено: {missing}")

    objects = []
    for event in events:
        recorded_at = event.recorded_at or datetime.now(timezone.utc)
        objects.append(
            SensorEvent(
                **event.model_dump(exclude={"recorded_at"}),
                recorded_at=recorded_at,
            )
        )

    db.add_all(objects)
    await db.commit()

    return MessageResponse(message=f"Створено {len(objects)} подій датчиків")


@router.get("", response_model=PaginatedResponse[SensorEventRead])
async def list_sensor_events(
    sensor_id: int | None = Query(None),
    from_time: datetime | None = Query(None),
    to_time: datetime | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(SensorEvent).options(selectinload(SensorEvent.sensor))

    if sensor_id:
        query = query.where(SensorEvent.sensor_id == sensor_id)
    if from_time:
        query = query.where(SensorEvent.recorded_at >= from_time)
    if to_time:
        query = query.where(SensorEvent.recorded_at <= to_time)

    query = query.order_by(desc(SensorEvent.recorded_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = [SensorEventRead.model_validate(e) for e in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/latest/{sensor_id}", response_model=SensorEventRead | None)
async def get_latest_sensor_event(
    sensor_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    sensor_result = await db.execute(select(Sensor).where(Sensor.sensor_id == sensor_id))
    if not sensor_result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Датчик не знайдено")

    result = await db.execute(
        select(SensorEvent)
        .where(SensorEvent.sensor_id == sensor_id)
        .order_by(desc(SensorEvent.recorded_at))
        .limit(1)
    )
    event = result.scalar_one_or_none()
    if event:
        return SensorEventRead.model_validate(event)
    return None