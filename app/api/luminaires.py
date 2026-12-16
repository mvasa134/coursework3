import io
from datetime import date, datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import structlog

from app.db.session import get_db
from app.api.filters import by_luminaire, by_controller
from app.models.controller import Controller
from app.models.luminaire import Luminaire
from app.models.zone import Zone
from app.schemas.luminaire import LuminaireCreate, LuminaireRead, LuminaireUpdate, LuminaireStatus
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_any_auth
from app.services.audit import log_audit
from app.services.export_import import (
    _fetch_luminaires_for_export,
    export_luminaires_csv,
    export_luminaires_xlsx,
    export_luminaires_geojson,
    import_luminaires_csv,
    decode_csv_bytes,
    import_luminaires_xlsx,
    create_luminaires_from_import,
)


logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/luminaires", tags=["Світильники"])


@router.post("", response_model=LuminaireRead, status_code=status.HTTP_201_CREATED)
async def create_luminaire(
    luminaire_data: LuminaireCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    ctrl_result = await db.execute(
        select(Controller).where(Controller.controller_id == luminaire_data.controller_id)
    )
    if not ctrl_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Контролер не знайдено")

    existing = await db.execute(
        select(Luminaire).where(
            Luminaire.controller_id == luminaire_data.controller_id,
            Luminaire.position_no == luminaire_data.position_no,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400, detail="Світильник з таким номером позиції на цьому контролері вже існує"
        )

    luminaire = Luminaire(**luminaire_data.model_dump())
    db.add(luminaire)
    await db.commit()
    await db.refresh(luminaire)
    return LuminaireRead.model_validate(luminaire)


@router.get("", response_model=PaginatedResponse[LuminaireRead])
async def list_luminaires(
    controller_id: int | None = Query(None, description="Фільтр по контролеру"),
    state: str | None = Query(None, pattern="^(normal|alarm|no_link)$", description="Фільтр по стану"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Luminaire).options(selectinload(Luminaire.controller).selectinload(Controller.zone))

    query = by_controller(query, Luminaire.controller_id, controller_serial, zone_name)
    if controller_id:
        query = query.where(Luminaire.controller_id == controller_id)
    if state:
        query = query.where(Luminaire.state == state)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()

    result = await db.execute(query.offset(skip).limit(page_size).order_by(Luminaire.luminaire_id))
    luminaires = []
    for l in result.scalars().all():
        luminaire_read = LuminaireRead.model_validate(l)
        luminaire_read.controller_serial = l.controller.serial_number if l.controller else None
        luminaire_read.zone_name = l.controller.zone.zone_name if l.controller and l.controller.zone else None
        luminaires.append(luminaire_read)

    return PaginatedResponse.create(luminaires, total, page, page_size)


@router.get("/status/map", response_model=PaginatedResponse[LuminaireStatus])
async def get_luminaires_for_map(
    zone_id: int | None = Query(None),
    state: str | None = Query(None, pattern="^(normal|alarm|no_link)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size
    query = (
        select(Luminaire, Controller, Zone)
        .join(Controller, Luminaire.controller_id == Controller.controller_id)
        .join(Zone, Controller.zone_id == Zone.zone_id)
    )
    if zone_id:
        query = query.where(Zone.zone_id == zone_id)
    if state:
        query = query.where(Luminaire.state == state)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(
        query.order_by(Luminaire.luminaire_id).offset(skip).limit(page_size)
    )

    items = []
    for l, c, z in result:
        items.append(
            LuminaireStatus(
                luminaire_id=l.luminaire_id,
                position_no=l.position_no,
                controller_id=c.controller_id,
                zone_id=z.zone_id,
                zone_name=z.zone_name,
                controller_serial=c.serial_number,
                latitude=float(l.latitude),
                longitude=float(l.longitude),
                current_brightness_pct=l.current_brightness_pct,
                state=l.state,
                controller_status=c.status,
            )
        )

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{luminaire_id}", response_model=LuminaireRead)
async def get_luminaire(
    luminaire_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(Luminaire)
        .options(selectinload(Luminaire.controller).selectinload(Controller.zone))
        .where(Luminaire.luminaire_id == luminaire_id)
    )
    luminaire = result.scalar_one_or_none()
    if not luminaire:
        raise HTTPException(status_code=404, detail="Світильник не знайдено")
    luminaire_read = LuminaireRead.model_validate(luminaire)
    luminaire_read.controller_serial = luminaire.controller.serial_number if luminaire.controller else None
    luminaire_read.zone_name = luminaire.controller.zone.zone_name if luminaire.controller and luminaire.controller.zone else None
    return luminaire_read


@router.patch("/{luminaire_id}", response_model=LuminaireRead)
async def update_luminaire(
    luminaire_id: int,
    luminaire_data: LuminaireUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Luminaire).where(Luminaire.luminaire_id == luminaire_id))
    luminaire = result.scalar_one_or_none()
    if not luminaire:
        raise HTTPException(status_code=404, detail="Світильник не знайдено")

    if luminaire_data.controller_id is not None:
        ctrl_result = await db.execute(
            select(Controller).where(Controller.controller_id == luminaire_data.controller_id)
        )
        if not ctrl_result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Контролер не знайдено")

        pos_no = luminaire_data.position_no or luminaire.position_no
        existing = await db.execute(
            select(Luminaire).where(
                Luminaire.controller_id == luminaire_data.controller_id,
                Luminaire.position_no == pos_no,
                Luminaire.luminaire_id != luminaire_id,
            )
        )
        if existing.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Номер позиції вже зайнятий на цьому контролері")

    update_data = luminaire_data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(luminaire, field, value)

    await db.commit()
    await db.refresh(luminaire)
    return LuminaireRead.model_validate(luminaire)


@router.delete("/{luminaire_id}", response_model=MessageResponse)
async def delete_luminaire(
    luminaire_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Luminaire).where(Luminaire.luminaire_id == luminaire_id))
    luminaire = result.scalar_one_or_none()
    if not luminaire:
        raise HTTPException(status_code=404, detail="Світильник не знайдено")

    from app.models.incident import Incident
    from app.models.sensor import Sensor
    from sqlalchemy import update

    n_inc = (await db.execute(
        select(func.count()).select_from(Incident).where(Incident.luminaire_id == luminaire_id)
    )).scalar_one()
    if n_inc:
        raise HTTPException(
            status_code=409,
            detail=f"Світильник має {n_inc} записів у журналі аварій, які зберігаються ≥3 роки. "
                   "Видалення заборонено.",
        )
    await db.execute(update(Sensor).where(Sensor.luminaire_id == luminaire_id).values(luminaire_id=None))
    await log_audit(db, current_user.user_id, "delete", "Luminaire", luminaire_id,
                    {"controller_id": luminaire.controller_id, "position_no": luminaire.position_no})
    await db.delete(luminaire)
    await db.commit()
    return MessageResponse(message="Світильник видалено")


@router.get("/export/csv")
async def export_luminaires_csv_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    rows = await _fetch_luminaires_for_export(db)
    csv_text = export_luminaires_csv(rows)
    return StreamingResponse(
        io.StringIO(csv_text),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="luminaires.csv"'},
    )


@router.get("/export/xlsx")
async def export_luminaires_xlsx_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    rows = await _fetch_luminaires_for_export(db)
    xlsx_bytes = export_luminaires_xlsx(rows)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="luminaires.xlsx"'},
    )


@router.get("/export/geojson")
async def export_luminaires_geojson_endpoint(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    rows = await _fetch_luminaires_for_export(db)
    return export_luminaires_geojson(rows)


MAX_IMPORT_BYTES = 5 * 1024 * 1024


async def _run_import(kind: str, file: UploadFile, db: AsyncSession, user) -> MessageResponse:
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Файл завеликий (максимум 5 МБ)")
    parse_errors: list[str] = []
    try:
        if kind == "CSV":
            parsed = import_luminaires_csv(decode_csv_bytes(raw), parse_errors)
        else:
            parsed = import_luminaires_xlsx(raw, parse_errors)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    created, errors = await create_luminaires_from_import(db, parsed, user.user_id)
    import re
    errors = sorted(parse_errors + errors, key=lambda e: int(m.group(1)) if (m := re.match(r"рядок (\d+)", e)) else 0)
    await log_audit(
        db, user.user_id, "import", "Luminaire", None,
        {"format": kind, "file": file.filename, "created": created, "errors": len(errors)},
    )
    await db.commit()
    detail = f"Імпортовано {kind}: створено {created} світильників."
    if errors:
        detail += f" Пропущено рядків: {len(errors)}. " + "; ".join(errors[:10])
        if len(errors) > 10:
            detail += f"; … ще {len(errors) - 10}"
    return MessageResponse(message=detail)


@router.post("/import/csv", response_model=MessageResponse)
async def import_luminaires_csv_endpoint(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    return await _run_import("CSV", file, db, current_user)


@router.post("/import/xlsx", response_model=MessageResponse)
async def import_luminaires_xlsx_endpoint(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    return await _run_import("XLSX", file, db, current_user)
