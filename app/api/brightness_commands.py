from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.services.audit import log_audit
from app.db.session import get_db
from app.api.filters import by_luminaire, by_controller
from app.models.brightness_command import BrightnessCommand
from app.models.luminaire import Luminaire
from app.models.controller import Controller
from app.models.user import User
from app.schemas.brightness_command import BrightnessCommandCreate, BrightnessCommandRead
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth, get_current_user
from app.mqtt.service import publish_brightness_command
from app.core.config import get_settings


router = APIRouter(prefix="/brightness-commands", tags=["Команди яскравості"])


async def _dispatch_manual(db: AsyncSession, luminaire_id: int, brightness_pct: int, user: User) -> BrightnessCommandRead:
    settings = get_settings()
    luminaire = (await db.execute(select(Luminaire).where(Luminaire.luminaire_id == luminaire_id))).scalar_one_or_none()
    if not luminaire:
        raise HTTPException(status_code=404, detail="Світильник не знайдено")
    if luminaire.state == "no_link":
        raise HTTPException(status_code=409, detail="Немає зв'язку з контролером світильника — команду не можна доставити")

    interval = settings.manual_command_min_interval_sec
    if interval > 0:
        cutoff = datetime.utcnow() - timedelta(seconds=interval)
        recent = (
            await db.execute(
                select(BrightnessCommand.command_id).where(
                    BrightnessCommand.luminaire_id == luminaire_id,
                    BrightnessCommand.source == "manual",
                    BrightnessCommand.created_at >= cutoff,
                ).limit(1)
            )
        ).first()
        if recent:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Захист від мерехтіння: повторна ручна команда можлива через {interval} с",
            )

    command = BrightnessCommand(
        luminaire_id=luminaire_id, user_id=user.user_id, brightness_pct=brightness_pct,
        source="manual", priority=3, status="pending",
    )
    db.add(command)
    await db.flush()

    sent = await publish_brightness_command(command)
    if sent:
        command.status = "sent"
        command.executed_at = datetime.utcnow()
        luminaire.current_brightness_pct = brightness_pct
    else:
        command.status = "failed"
    await log_audit(
        db, user.user_id, "manual_dim", "Luminaire", luminaire_id,
        {"command_id": command.command_id, "brightness_pct": brightness_pct, "status": command.status},
    )
    await db.commit()
    await db.refresh(command)
    return BrightnessCommandRead.model_validate(command)


@router.post("", response_model=BrightnessCommandRead, status_code=status.HTTP_201_CREATED)
async def create_brightness_command(
    command_data: BrightnessCommandCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    """Створити команду керування яскравістю (через API завжди ручна — автоматичні формує планувальник)."""
    return await _dispatch_manual(db, command_data.luminaire_id, command_data.brightness_pct, current_user)


@router.post("/manual", response_model=BrightnessCommandRead)
async def manual_dim(
    luminaire_id: int,
    brightness_pct: int = Query(..., ge=0, le=100),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    return await _dispatch_manual(db, luminaire_id, brightness_pct, current_user)


@router.get("", response_model=PaginatedResponse[BrightnessCommandRead])
async def list_brightness_commands(
    luminaire_id: int | None = Query(None),
    source: str | None = Query(None, pattern="^(schedule|wave|manual)$"),
    status: str | None = Query(None, pattern="^(pending|sent|confirmed|failed)$"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(BrightnessCommand).options(
        selectinload(BrightnessCommand.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
        selectinload(BrightnessCommand.user),
    )

    query = by_luminaire(query, BrightnessCommand.luminaire_id, controller_serial, zone_name)
    if luminaire_id:
        query = query.where(BrightnessCommand.luminaire_id == luminaire_id)
    if source:
        query = query.where(BrightnessCommand.source == source)
    if status:
        query = query.where(BrightnessCommand.status == status)

    query = query.order_by(desc(BrightnessCommand.created_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for c in result.scalars().all():
        cmd_read = BrightnessCommandRead.model_validate(c)
        cmd_read.controller_serial = c.luminaire.controller.serial_number if c.luminaire and c.luminaire.controller else None
        cmd_read.zone_name = c.luminaire.controller.zone.zone_name if c.luminaire and c.luminaire.controller and c.luminaire.controller.zone else None
        items.append(cmd_read)

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{command_id}", response_model=BrightnessCommandRead)
async def get_brightness_command(
    command_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(BrightnessCommand)
        .options(
            selectinload(BrightnessCommand.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
            selectinload(BrightnessCommand.user),
        )
        .where(BrightnessCommand.command_id == command_id)
    )
    command = result.scalar_one_or_none()
    if not command:
        raise HTTPException(status_code=404, detail="Команду не знайдено")
    cmd_read = BrightnessCommandRead.model_validate(command)
    cmd_read.controller_serial = command.luminaire.controller.serial_number if command.luminaire and command.luminaire.controller else None
    cmd_read.zone_name = command.luminaire.controller.zone.zone_name if command.luminaire and command.luminaire.controller and command.luminaire.controller.zone else None
    return cmd_read


@router.post("/{command_id}/retry", response_model=BrightnessCommandRead)
async def retry_command(
    command_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(
        select(BrightnessCommand).where(BrightnessCommand.command_id == command_id)
    )
    command = result.scalar_one_or_none()
    if not command:
        raise HTTPException(status_code=404, detail="Команду не знайдено")

    if command.status not in ("failed", "pending"):
        raise HTTPException(status_code=400, detail="Можна повторити тільки failed/pending команди")

    lum_result = await db.execute(select(Luminaire).where(Luminaire.luminaire_id == command.luminaire_id))
    luminaire = lum_result.scalar_one_or_none()
    if not luminaire:
        raise HTTPException(status_code=404, detail="Світильник не знайдено")
    if luminaire.state == "no_link":
        raise HTTPException(status_code=409, detail="Немає зв'язку з контролером світильника")

    command.status = "pending"
    await db.commit()

    try:
        sent = await publish_brightness_command(command)
        if sent:
            command.status = "sent"
            command.executed_at = datetime.now(timezone.utc)
            luminaire.current_brightness_pct = command.brightness_pct
        else:
            command.status = "failed"

        await log_audit(
            db,
            current_user.user_id,
            "brightness_command",
            "Luminaire",
            luminaire.luminaire_id,
            {"command_id": command.command_id, "brightness_pct": command.brightness_pct, "status": command.status},
        )
        await db.commit()
        await db.refresh(command)
    except Exception:
        command.status = "failed"
        await db.commit()

    await db.refresh(command)
    return BrightnessCommandRead.model_validate(command)