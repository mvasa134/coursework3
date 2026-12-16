from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.api.filters import by_luminaire, by_controller
from app.models.sensor import Sensor
from app.models.controller import Controller
from app.models.luminaire import Luminaire
from app.schemas.sensor import SensorCreate, SensorRead, SensorUpdate
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_any_auth

router = APIRouter(prefix="/sensors", tags=["Датчики"])


@router.post("", response_model=SensorRead, status_code=status.HTTP_201_CREATED)
async def create_sensor(
    sensor_data: SensorCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    ctrl_result = await db.execute(
        select(Controller).where(Controller.controller_id == sensor_data.controller_id)
    )
    if not ctrl_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Контролер не знайдено")

    if sensor_data.luminaire_id:
        lum_result = await db.execute(
            select(Luminaire).where(Luminaire.luminaire_id == sensor_data.luminaire_id)
        )
        if not lum_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Світильник не знайдено")

    sensor = Sensor(**sensor_data.model_dump())
    db.add(sensor)
    await db.commit()
    await db.refresh(sensor)
    return SensorRead.model_validate(sensor)


@router.get("", response_model=PaginatedResponse[SensorRead])
async def list_sensors(
    controller_id: int | None = Query(None),
    luminaire_id: int | None = Query(None),
    sensor_type: str | None = Query(None, pattern="^(motion|light)$"),
    is_active: bool | None = Query(None),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Sensor).options(
        selectinload(Sensor.controller).selectinload(Controller.zone),
        selectinload(Sensor.luminaire),
    )

    query = by_controller(query, Sensor.controller_id, controller_serial, zone_name)
    if controller_id:
        query = query.where(Sensor.controller_id == controller_id)
    if luminaire_id:
        query = query.where(Sensor.luminaire_id == luminaire_id)
    if sensor_type:
        query = query.where(Sensor.sensor_type == sensor_type)
    if is_active is not None:
        query = query.where(Sensor.is_active == is_active)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size).order_by(Sensor.sensor_id))
    sensors = []
    for s in result.scalars().all():
        sensor_read = SensorRead.model_validate(s)
        sensor_read.controller_serial = s.controller.serial_number if s.controller else None
        sensor_read.zone_name = s.controller.zone.zone_name if s.controller and s.controller.zone else None
        sensors.append(sensor_read)

    return PaginatedResponse.create(sensors, total, page, page_size)


@router.get("/{sensor_id}", response_model=SensorRead)
async def get_sensor(
    sensor_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(Sensor)
        .options(
            selectinload(Sensor.controller).selectinload(Controller.zone),
            selectinload(Sensor.luminaire),
        )
        .where(Sensor.sensor_id == sensor_id)
    )
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Датчик не знайдено")
    sensor_read = SensorRead.model_validate(sensor)
    sensor_read.controller_serial = sensor.controller.serial_number if sensor.controller else None
    sensor_read.zone_name = sensor.controller.zone.zone_name if sensor.controller and sensor.controller.zone else None
    return sensor_read


@router.patch("/{sensor_id}", response_model=SensorRead)
async def update_sensor(
    sensor_id: int,
    sensor_data: SensorUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Sensor).where(Sensor.sensor_id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Датчик не знайдено")

    if sensor_data.controller_id is not None:
        ctrl_result = await db.execute(
            select(Controller).where(Controller.controller_id == sensor_data.controller_id)
        )
        if not ctrl_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Контролер не знайдено")

    if sensor_data.luminaire_id is not None:
        lum_result = await db.execute(
            select(Luminaire).where(Luminaire.luminaire_id == sensor_data.luminaire_id)
        )
        if not lum_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Світильник не знайдено")

    update_data = sensor_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(sensor, field, value)

    await db.commit()
    await db.refresh(sensor)
    return SensorRead.model_validate(sensor)


@router.delete("/{sensor_id}", response_model=MessageResponse)
async def delete_sensor(
    sensor_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Sensor).where(Sensor.sensor_id == sensor_id))
    sensor = result.scalar_one_or_none()
    if not sensor:
        raise HTTPException(status_code=404, detail="Датчик не знайдено")

    await db.delete(sensor)
    await db.commit()
    return MessageResponse(message="Датчик видалено")