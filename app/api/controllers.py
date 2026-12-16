import re

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from app.services.audit import log_audit
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.api.filters import by_controller
from app.models.controller import Controller
from app.models.zone import Zone
from app.schemas.controller import ControllerCreate, ControllerRead, ControllerUpdate
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth


def _clean_serial(serial: str) -> str:
    return re.sub(r"[^A-Za-z0-9\-]", "-", serial).strip("-") or "unknown"


router = APIRouter(prefix="/controllers", tags=["Контролери (ШУВО)"])


@router.post("", response_model=ControllerRead, status_code=status.HTTP_201_CREATED)
async def create_controller(
    controller_data: ControllerCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    zone_result = await db.execute(select(Zone).where(Zone.zone_id == controller_data.zone_id))
    if not zone_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Зону не знайдено")

    serial = _clean_serial(controller_data.serial_number)
    if serial == "unknown":
        raise HTTPException(status_code=400, detail="serial_number містить лише недопустимі символи")

    existing = await db.execute(
        select(Controller).where(Controller.serial_number == serial)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Контролер з таким серійним номером вже існує")

    controller = Controller(
        zone_id=controller_data.zone_id,
        serial_number=serial,
        ip_address=controller_data.ip_address,
        firmware_version=controller_data.firmware_version,
        is_simulator=controller_data.is_simulator,
    )
    db.add(controller)
    await db.commit()
    await db.refresh(controller)
    return ControllerRead.model_validate(controller)


@router.get("", response_model=PaginatedResponse[ControllerRead])
async def list_controllers(
    zone_id: int | None = Query(None, description="Фільтр по зоні"),
    status: str | None = Query(None, pattern="^(online|offline)$", description="Фільтр по статусу"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(500, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Controller).options(selectinload(Controller.zone))

    if zone_id:
        query = query.where(Controller.zone_id == zone_id)
    if status:
        query = query.where(Controller.status == status)
    query = by_controller(query, Controller.controller_id, None, zone_name)

    count_query = select(func.count()).select_from(query.subquery())
    total = (await db.execute(count_query)).scalar_one()

    result = await db.execute(query.offset(skip).limit(page_size).order_by(Controller.serial_number))
    controllers = []
    for c in result.scalars().all():
        controller_read = ControllerRead.model_validate(c)
        controller_read.zone_name = c.zone.zone_name if c.zone else None
        controllers.append(controller_read)

    return PaginatedResponse.create(controllers, total, page, page_size)


@router.get("/{controller_id}", response_model=ControllerRead)
async def get_controller(
    controller_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(Controller).options(selectinload(Controller.zone)).where(Controller.controller_id == controller_id)
    )
    controller = result.scalar_one_or_none()
    if not controller:
        raise HTTPException(status_code=404, detail="Контролер не знайдено")
    controller_read = ControllerRead.model_validate(controller)
    controller_read.zone_name = controller.zone.zone_name if controller.zone else None
    return controller_read


@router.patch("/{controller_id}", response_model=ControllerRead)
async def update_controller(
    controller_id: int,
    controller_data: ControllerUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Controller).where(Controller.controller_id == controller_id))
    controller = result.scalar_one_or_none()
    if not controller:
        raise HTTPException(status_code=404, detail="Контролер не знайдено")

    if controller_data.zone_id is not None:
        zone_result = await db.execute(select(Zone).where(Zone.zone_id == controller_data.zone_id))
        if not zone_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Зону не знайдено")

    update_data = controller_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(controller, field, value)

    await db.commit()
    await db.refresh(controller)
    return ControllerRead.model_validate(controller)


@router.delete("/{controller_id}", response_model=MessageResponse)
async def delete_controller(
    controller_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Controller).where(Controller.controller_id == controller_id))
    controller = result.scalar_one_or_none()
    if not controller:
        raise HTTPException(status_code=404, detail="Контролер не знайдено")

    from app.models.luminaire import Luminaire
    n_lum = (await db.execute(
        select(func.count()).select_from(Luminaire).where(Luminaire.controller_id == controller_id)
    )).scalar_one()
    if n_lum:
        raise HTTPException(status_code=409, detail=f"До ШУВО підключено {n_lum} світильників — спочатку видаліть або перенесіть їх.")
    await log_audit(db, current_user.user_id, "delete", "Controller", controller_id, {"serial": controller.serial_number})
    await db.delete(controller)
    await db.commit()
    return MessageResponse(message="Контролер видалено")