from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.services.audit import log_audit
from app.services.incident_flow import ClosureError, force_resolve, on_incident_status, request_closure, return_to_work
from app.models.work_order import WorkOrder
from app.db.session import get_db
from app.api.filters import by_luminaire, by_controller
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.controller import Controller
from app.models.threshold import Threshold
from app.schemas.incident import ClosureRequest, IncidentRead, IncidentUpdate, ReturnToWork
from app.schemas.common import PaginatedResponse
from app.core.security import require_admin, require_dispatcher, require_engineer, require_any_auth


router = APIRouter(prefix="/incidents", tags=["Аварії"])


async def _read_incident(db: AsyncSession, incident_id: int) -> IncidentRead:
    res = await db.execute(
        select(Incident)
        .options(
            selectinload(Incident.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
            selectinload(Incident.threshold),
            selectinload(Incident.work_order).selectinload(WorkOrder.incidents),
        )
        .where(Incident.incident_id == incident_id)
        .execution_options(populate_existing=True)
    )
    incident = res.scalar_one()
    incident_read = IncidentRead.model_validate(incident)
    incident_read.controller_serial = incident.luminaire.controller.serial_number if incident.luminaire and incident.luminaire.controller else None
    incident_read.zone_name = incident.luminaire.controller.zone.zone_name if incident.luminaire and incident.luminaire.controller and incident.luminaire.controller.zone else None
    return incident_read


@router.get("", response_model=PaginatedResponse[IncidentRead])
async def list_incidents(
    luminaire_id: int | None = Query(None),
    work_order_id: int | None = Query(None, description="Аварії наряду"),
    no_work_order: bool = Query(False, description="Лише аварії без наряду (або з закритим нарядом)"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    status: str | None = Query(None, pattern="^(open|in_progress|verifying|resolved)$"),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    from_time: str | None = Query(None, description="ISO 8601 datetime"),
    to_time: str | None = Query(None, description="ISO 8601 datetime"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(Incident).options(
        selectinload(Incident.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
        selectinload(Incident.threshold),
        selectinload(Incident.work_order).selectinload(WorkOrder.incidents),
    )

    query = by_luminaire(query, Incident.luminaire_id, controller_serial, zone_name)
    if luminaire_id:
        query = query.where(Incident.luminaire_id == luminaire_id)
    if work_order_id:
        query = query.where(Incident.work_order_id == work_order_id)
    if no_work_order:
        query = query.where(Incident.work_order_id.is_(None))
    if status:
        query = query.where(Incident.status == status)
    if severity:
        query = query.where(Incident.severity == severity)
    if from_time:
        from datetime import datetime
        query = query.where(Incident.detected_at >= datetime.fromisoformat(from_time))
    if to_time:
        from datetime import datetime
        query = query.where(Incident.detected_at <= datetime.fromisoformat(to_time))

    query = query.order_by(desc(Incident.detected_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for i in result.scalars().all():
        incident_read = IncidentRead.model_validate(i)
        incident_read.controller_serial = i.luminaire.controller.serial_number if i.luminaire and i.luminaire.controller else None
        incident_read.zone_name = i.luminaire.controller.zone.zone_name if i.luminaire and i.luminaire.controller and i.luminaire.controller.zone else None
        items.append(incident_read)

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{incident_id}", response_model=IncidentRead)
async def get_incident(
    incident_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(Incident)
        .options(
            selectinload(Incident.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
            selectinload(Incident.threshold),
            selectinload(Incident.work_order).selectinload(WorkOrder.incidents),
            selectinload(Incident.notifications),
        )
        .where(Incident.incident_id == incident_id)
    )
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Аварію не знайдено")
    incident_read = IncidentRead.model_validate(incident)
    incident_read.controller_serial = incident.luminaire.controller.serial_number if incident.luminaire and incident.luminaire.controller else None
    incident_read.zone_name = incident.luminaire.controller.zone.zone_name if incident.luminaire and incident.luminaire.controller and incident.luminaire.controller.zone else None
    return incident_read


async def _load(db: AsyncSession, incident_id: int) -> Incident:
    incident = (await db.execute(select(Incident).where(Incident.incident_id == incident_id))).scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Аварію не знайдено")
    return incident


def _is_admin(user) -> bool:
    return getattr(getattr(user, "role", None), "role_name", None) == "Адміністратор"


async def _do_request_closure(db: AsyncSession, incident: Incident, user, note: str | None) -> None:
    try:
        await request_closure(db, incident, user.user_id, note)
    except ClosureError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await on_incident_status(db, incident)
    await log_audit(db, user.user_id, "request_incident_closure", "Incident", incident.incident_id, {"note": note})


async def _do_force_close(db: AsyncSession, incident: Incident, user, note: str | None) -> None:
    if not note or len(note.strip()) < 3:
        raise HTTPException(status_code=400, detail="Для примусового закриття вкажіть пояснення")
    try:
        await force_resolve(db, incident, f"{note.strip()} ({user.full_name})")
    except ClosureError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await log_audit(db, user.user_id, "force_close_incident", "Incident", incident.incident_id, {"note": note})


@router.patch("/{incident_id}", response_model=IncidentRead)
async def update_incident(
    incident_id: int,
    incident_data: IncidentUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):

    incident = await _load(db, incident_id)
    new_status = incident_data.status
    note = incident_data.note
    if new_status is None or new_status == incident.status:
        return await _read_incident(db, incident_id)
    if incident.status == "resolved":
        raise HTTPException(status_code=400, detail="Аварію вже закрито")

    if new_status == "verifying":
        await _do_request_closure(db, incident, current_user, note)
    elif new_status == "resolved":
        if not _is_admin(current_user):
            raise HTTPException(
                status_code=403,
                detail="Аварія закривається лише після підтвердження телеметрією. Подайте запит на закриття.",
            )
        await _do_force_close(db, incident, current_user, note)
    else:
        if incident.status == "verifying":
            await return_to_work(db, incident, note or f"Запит на закриття скасовано ({current_user.full_name})")
            if new_status == "open":
                incident.status = "open"
        else:
            incident.status = new_status
        await on_incident_status(db, incident)
        await log_audit(db, current_user.user_id, "update_incident", "Incident", incident_id, {"status": new_status})
    await db.commit()
    return await _read_incident(db, incident_id)


@router.post("/{incident_id}/request-closure", response_model=IncidentRead)
async def request_incident_closure(
    incident_id: int,
    body: ClosureRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    incident = await _load(db, incident_id)
    role = getattr(getattr(current_user, "role", None), "role_name", None)
    if role not in ("Адміністратор", "Диспетчер"):
        wo = await db.get(WorkOrder, incident.work_order_id) if incident.work_order_id else None
        if not (role == "Інженер" and wo is not None and wo.assigned_to == current_user.user_id):
            raise HTTPException(status_code=403, detail="Недостатньо прав для запиту на закриття")
    await _do_request_closure(db, incident, current_user, body.note)
    await db.commit()
    return await _read_incident(db, incident_id)


@router.post("/{incident_id}/return-to-work", response_model=IncidentRead)
async def return_incident_to_work(
    incident_id: int,
    body: ReturnToWork,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    incident = await _load(db, incident_id)
    try:
        await return_to_work(db, incident, f"{body.reason.strip()} ({current_user.full_name})")
    except ClosureError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await on_incident_status(db, incident)
    await log_audit(db, current_user.user_id, "return_incident_to_work", "Incident", incident_id, {"reason": body.reason})
    await db.commit()
    return await _read_incident(db, incident_id)


@router.post("/{incident_id}/force-close", response_model=IncidentRead)
async def force_close_incident(
    incident_id: int,
    body: ClosureRequest,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    incident = await _load(db, incident_id)
    await _do_force_close(db, incident, current_user, body.note)
    await db.commit()
    return await _read_incident(db, incident_id)


@router.get("/stats/summary")
async def incidents_summary(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    from sqlalchemy import case

    status_query = select(
        Incident.status,
        func.count(Incident.incident_id).label("count"),
    ).group_by(Incident.status)
    status_result = await db.execute(status_query)
    by_status = {row.status: row.count for row in status_result}

    severity_query = select(
        Incident.severity,
        func.count(Incident.incident_id).label("count"),
    ).group_by(Incident.severity)
    severity_result = await db.execute(severity_query)
    by_severity = {row.severity: row.count for row in severity_result}

    critical_open = (
        await db.execute(
            select(func.count(Incident.incident_id)).where(
                Incident.severity.in_(["critical", "high"]),
                Incident.status == "open",
            )
        )
    ).scalar_one()

    return {
        "by_status": by_status,
        "by_severity": by_severity,
        "critical_high_open": critical_open,
        "total_open": by_status.get("open", 0),
        "total_in_progress": by_status.get("in_progress", 0),
        "total_verifying": by_status.get("verifying", 0),
        "total_resolved": by_status.get("resolved", 0),
    }