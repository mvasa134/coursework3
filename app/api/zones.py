import re

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import BaseModel, Field
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.zone import Zone
from app.schemas.zone import ZoneCreate, ZoneRead, ZoneUpdate
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth
from app.services.audit import log_audit


def _clean_zone_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9\- ]", "-", name).strip() or "zone"


router = APIRouter(prefix="/zones", tags=["Зони освітлення"])


@router.post("", response_model=ZoneRead, status_code=status.HTTP_201_CREATED)
async def create_zone(
    zone_data: ZoneCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    zone_name = _clean_zone_name(zone_data.zone_name)

    zone = Zone(
        zone_name=zone_name,
        description=zone_data.description,
        latitude=zone_data.latitude,
        longitude=zone_data.longitude,
        mode=zone_data.mode,
        min_brightness_pct=zone_data.min_brightness_pct,
        autonomous_mode=zone_data.autonomous_mode,
        safe_brightness_pct=zone_data.safe_brightness_pct,
    )
    db.add(zone)
    await db.commit()
    await db.refresh(zone)
    return ZoneRead.model_validate(zone)


@router.get("", response_model=PaginatedResponse[ZoneRead])
async def list_zones(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    total = (await db.execute(select(func.count(Zone.zone_id)))).scalar_one()

    result = await db.execute(
        select(Zone).offset(skip).limit(page_size).order_by(Zone.zone_name)
    )
    zones = [ZoneRead.model_validate(z) for z in result.scalars().all()]

    return PaginatedResponse.create(zones, total, page, page_size)


@router.get("/{zone_id}", response_model=ZoneRead)
async def get_zone(
    zone_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(select(Zone).where(Zone.zone_id == zone_id))
    zone = result.scalar_one_or_none()
    if not zone:
        raise HTTPException(status_code=404, detail="Зону не знайдено")
    return ZoneRead.model_validate(zone)


@router.patch("/{zone_id}", response_model=ZoneRead)
async def update_zone(
    zone_id: int,
    zone_data: ZoneUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Zone).where(Zone.zone_id == zone_id))
    zone = result.scalar_one_or_none()
    if not zone:
        raise HTTPException(status_code=404, detail="Зону не знайдено")

    update_data = zone_data.model_dump(exclude_unset=True)
    if "zone_name" in update_data:
        update_data["zone_name"] = _clean_zone_name(update_data["zone_name"])
    for field, value in update_data.items():
        setattr(zone, field, value)

    await db.commit()
    await db.refresh(zone)
    return ZoneRead.model_validate(zone)


class ZoneModeUpdate(BaseModel):
    mode: str = Field(pattern="^(normal|holiday|curfew)$")
    mode_until: Optional[datetime] = None


@router.patch("/{zone_id}/mode", response_model=ZoneRead)
async def set_zone_mode(
    zone_id: int,
    mode_data: ZoneModeUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(select(Zone).where(Zone.zone_id == zone_id))
    zone = result.scalar_one_or_none()
    if not zone:
        raise HTTPException(status_code=404, detail="Зону не знайдено")

    until = mode_data.mode_until
    if until is not None:
        if until.tzinfo is not None:
            until = until.astimezone(timezone.utc).replace(tzinfo=None)
        if until <= datetime.utcnow():
            raise HTTPException(status_code=400, detail="Час завершення режиму має бути в майбутньому")
    old_mode = zone.mode
    zone.mode = mode_data.mode
    zone.mode_until = until if mode_data.mode != "normal" else None
    await log_audit(db, current_user.user_id, "set_zone_mode", "Zone", zone_id,
                    {"from": old_mode, "to": zone.mode, "until": zone.mode_until})
    await db.commit()
    await db.refresh(zone)
    return ZoneRead.model_validate(zone)


class ZoneSafeModeUpdate(BaseModel):
    autonomous_mode: Optional[bool] = None
    safe_brightness_pct: Optional[int] = Field(default=None, ge=0, le=100)


@router.patch("/{zone_id}/safe-mode", response_model=ZoneRead)
async def set_zone_safe_mode(
    zone_id: int,
    safe_data: ZoneSafeModeUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(select(Zone).where(Zone.zone_id == zone_id))
    zone = result.scalar_one_or_none()
    if not zone:
        raise HTTPException(status_code=404, detail="Зону не знайдено")

    update_data = safe_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(zone, field, value)
    await log_audit(db, current_user.user_id, "set_zone_safe_mode", "Zone", zone_id, update_data)

    await db.commit()
    await db.refresh(zone)
    return ZoneRead.model_validate(zone)


@router.delete("/{zone_id}", response_model=MessageResponse)
async def delete_zone(
    zone_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Zone).where(Zone.zone_id == zone_id))
    zone = result.scalar_one_or_none()
    if not zone:
        raise HTTPException(status_code=404, detail="Зону не знайдено")

    from app.models.controller import Controller
    n_ctrl = (await db.execute(
        select(func.count()).select_from(Controller).where(Controller.zone_id == zone_id)
    )).scalar_one()
    if n_ctrl:
        raise HTTPException(status_code=409, detail=f"У зоні {n_ctrl} ШУВО — спочатку перенесіть або видаліть їх.")
    await log_audit(db, current_user.user_id, "delete", "Zone", zone_id, {"zone_name": zone.zone_name})
    await db.delete(zone)
    await db.commit()
    return MessageResponse(message="Зону видалено")