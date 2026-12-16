from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.api.filters import luminaire_ids
from app.models.work_order import WorkOrder
from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.controller import Controller
from app.models.user import Role, User
from app.schemas.work_order import (
    EngineerRead, WorkOrderCreate, WorkOrderIncident, WorkOrderIncidentsAdd, WorkOrderRead, WorkOrderUpdate,
)
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_engineer, require_any_auth, get_current_user
from app.services.audit import log_audit
from app.services import notify
from app.services.incident_flow import (
    MAX_WORK_ORDER_INCIDENTS, ClosureError, attach_incidents, cancel_work_order_verification, detach_incident,
    on_work_order_status, refresh_luminaire_state, request_work_order_closure,
)


router = APIRouter(prefix="/work-orders", tags=["Наряди на ремонт"])

ENGINEER_ROLE = "Інженер"


_WO_LOAD = (
    selectinload(WorkOrder.incidents).selectinload(Incident.luminaire).selectinload(Luminaire.controller).selectinload(Controller.zone),
    selectinload(WorkOrder.creator),
    selectinload(WorkOrder.assignee),
)


def _fill_location(wo_read: WorkOrderRead, wo: WorkOrder) -> None:
    briefs = []
    for inc in wo.loaded_incidents:
        lum = inc.__dict__.get("luminaire")
        ctrl = lum.controller if lum is not None else None
        briefs.append(WorkOrderIncident(
            incident_id=inc.incident_id, incident_type=inc.incident_type, severity=inc.severity, status=inc.status,
            detected_at=inc.detected_at, resolved_at=inc.resolved_at, verification_note=inc.verification_note,
            luminaire_id=inc.luminaire_id,
            position_no=lum.position_no if lum is not None else None,
            latitude=float(lum.latitude) if lum is not None and lum.latitude is not None else None,
            longitude=float(lum.longitude) if lum is not None and lum.longitude is not None else None,
            controller_serial=ctrl.serial_number if ctrl is not None else None,
        ))
    wo_read.incidents = briefs
    main = wo.incident
    if main is None:
        return
    wo_read.incident_type, wo_read.severity = main.incident_type, main.severity
    lum = main.luminaire
    if lum is None:
        return
    wo_read.luminaire_id = lum.luminaire_id
    wo_read.position_no = lum.position_no
    wo_read.latitude = float(lum.latitude) if lum.latitude is not None else None
    wo_read.longitude = float(lum.longitude) if lum.longitude is not None else None
    ctrl = lum.controller
    if ctrl is not None:
        wo_read.controller_serial = ctrl.serial_number
        wo_read.zone_name = ctrl.zone.zone_name if ctrl.zone is not None else None


def _to_read(wo: WorkOrder) -> WorkOrderRead:
    wo_read = WorkOrderRead.model_validate(wo)
    _fill_location(wo_read, wo)
    return wo_read


async def _incidents_for(db: AsyncSession, ids: list[int], wo_id: int | None = None) -> list[Incident]:
    res = await db.execute(select(Incident).where(Incident.incident_id.in_(ids)))
    found = {i.incident_id: i for i in res.scalars().all()}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(status_code=404, detail=f"Аварію не знайдено: #{', #'.join(map(str, missing))}")
    for iid in ids:
        inc = found[iid]
        if inc.status == "resolved":
            raise HTTPException(status_code=400, detail=f"Аварію #{iid} уже закрито — до наряду її не додати")
        if inc.work_order_id and inc.work_order_id != wo_id:
            other = await db.get(WorkOrder, inc.work_order_id)
            if other is not None and other.status != "closed":
                origin = "автоматично" if other.created_by is None else "вручну"
                raise HTTPException(
                    status_code=400,
                    detail=f"Аварія #{iid} уже в наряді #{other.work_order_id} ({origin}). "
                           f"Додайте інші аварії до нього або вилучіть її звідти.",
                )
    return [found[i] for i in ids]


async def _get_engineer(db: AsyncSession, user_id: int) -> User:
    res = await db.execute(
        select(User).join(Role, Role.role_id == User.role_id).where(
            User.user_id == user_id, Role.role_name == ENGINEER_ROLE, User.is_active == True
        )
    )
    eng = res.scalar_one_or_none()
    if not eng:
        raise HTTPException(status_code=400, detail="Призначений користувач не є активним інженером")
    return eng


async def _read_work_order(db: AsyncSession, work_order_id: int) -> WorkOrderRead:
    res = await db.execute(
        select(WorkOrder)
        .options(*_WO_LOAD)
        .where(WorkOrder.work_order_id == work_order_id)
        .execution_options(populate_existing=True)
    )
    return _to_read(res.scalar_one())


@router.get("/engineers", response_model=list[EngineerRead])
async def list_engineers(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    res = await db.execute(
        select(User).join(Role, Role.role_id == User.role_id).where(
            Role.role_name == ENGINEER_ROLE, User.is_active == True
        ).order_by(User.full_name)
    )
    return [EngineerRead.model_validate(u) for u in res.scalars().all()]


@router.post("", response_model=WorkOrderRead, status_code=status.HTTP_201_CREATED)
async def create_work_order(
    wo_data: WorkOrderCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    incidents = await _incidents_for(db, wo_data.incident_ids)
    if wo_data.assigned_to:
        await _get_engineer(db, wo_data.assigned_to)

    work_order = WorkOrder(
        assigned_to=wo_data.assigned_to,
        description=wo_data.description,
        created_by=current_user.user_id,
        status="assigned" if wo_data.assigned_to else "new",
    )
    db.add(work_order)
    await db.flush()
    for inc in incidents:
        inc.work_order_id = work_order.work_order_id
        if inc.status == "open":
            inc.status = "in_progress"
    await db.flush()
    await log_audit(db, current_user.user_id, "create_work_order", "WorkOrder", work_order.work_order_id,
                    {"incident_ids": wo_data.incident_ids, "assigned_to": wo_data.assigned_to})
    if work_order.assigned_to:
        await _notify_assigned(db, work_order, current_user.full_name)
    await db.commit()
    return await _read_work_order(db, work_order.work_order_id)


@router.post("/{work_order_id}/incidents", response_model=WorkOrderRead)
async def add_work_order_incidents(
    work_order_id: int,
    body: WorkOrderIncidentsAdd,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Наряд не знайдено")
    if wo.status == "closed":
        raise HTTPException(status_code=400, detail="Наряд уже закрито")
    ids = [i for i in dict.fromkeys(body.incident_ids)]
    incidents = [i for i in await _incidents_for(db, ids, wo.work_order_id) if i.work_order_id != wo.work_order_id]
    if not incidents:
        raise HTTPException(status_code=400, detail="Ці аварії вже в наряді")
    current = (await db.execute(select(func.count()).where(Incident.work_order_id == wo.work_order_id))).scalar_one()
    if current + len(incidents) > MAX_WORK_ORDER_INCIDENTS:
        raise HTTPException(status_code=400, detail=f"У наряді може бути не більше {MAX_WORK_ORDER_INCIDENTS} аварій")
    for inc in incidents:
        if inc.status == "open":
            inc.status = "in_progress"
    await attach_incidents(db, wo, incidents)
    if wo.status == "verifying":
        wo.status = "in_progress"
        await on_work_order_status(db, wo)
    for inc in incidents:
        await refresh_luminaire_state(db, inc.luminaire_id)
    await log_audit(db, current_user.user_id, "add_work_order_incidents", "WorkOrder", wo.work_order_id,
                    {"incident_ids": [i.incident_id for i in incidents]})
    if wo.assigned_to:
        wo_id, inc_ids = wo.work_order_id, [i.incident_id for i in incidents]

        def _run(sync_db):
            sync_wo = sync_db.get(WorkOrder, wo_id)
            for iid in inc_ids:
                notify.notify_wo_incident_added(sync_db, sync_wo, sync_db.get(Incident, iid))

        await db.run_sync(_run)
    await db.commit()
    return await _read_work_order(db, wo.work_order_id)


@router.delete("/{work_order_id}/incidents/{incident_id}", response_model=WorkOrderRead)
async def remove_work_order_incident(
    work_order_id: int,
    incident_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    wo = await db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Наряд не знайдено")
    if wo.status == "closed":
        raise HTTPException(status_code=400, detail="Наряд уже закрито")
    inc = await db.get(Incident, incident_id)
    if inc is None or inc.work_order_id != wo.work_order_id:
        raise HTTPException(status_code=404, detail="Цієї аварії немає в наряді")
    if inc.status == "resolved":
        raise HTTPException(status_code=400, detail="Закриту аварію не вилучають — вона частина історії наряду")
    count = (await db.execute(select(func.count()).where(Incident.work_order_id == wo.work_order_id))).scalar_one()
    if count <= 1:
        raise HTTPException(status_code=400, detail="Це остання аварія наряду — змініть наряд замість вилучення")
    await detach_incident(db, wo, inc)
    await log_audit(db, current_user.user_id, "remove_work_order_incident", "WorkOrder", wo.work_order_id,
                    {"incident_id": incident_id})
    await db.commit()
    return await _read_work_order(db, wo.work_order_id)


@router.get("", response_model=PaginatedResponse[WorkOrderRead])
async def list_work_orders(
    status: str | None = Query(None, pattern="^(new|assigned|in_progress|verifying|closed)$"),
    assigned_to: int | None = Query(None, description="Фільтр по інженеру"),
    incident_id: int | None = Query(None, description="Наряд, що містить цю аварію"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_engineer),
):
    skip = (page - 1) * page_size

    query = select(WorkOrder).options(*_WO_LOAD)

    if incident_id:
        query = query.where(WorkOrder.incidents.any(Incident.incident_id == incident_id))
    lum_ids = luminaire_ids(controller_serial, zone_name)
    if lum_ids is not None:
        query = query.where(WorkOrder.incidents.any(Incident.luminaire_id.in_(lum_ids)))
    if status:
        query = query.where(WorkOrder.status == status)
    if assigned_to:
        query = query.where(WorkOrder.assigned_to == assigned_to)

    if current_user.role and current_user.role.role_name == "Інженер":
        query = query.where(WorkOrder.assigned_to == current_user.user_id)

    query = query.order_by(desc(WorkOrder.created_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for wo in result.scalars().all():
        items.append(_to_read(wo))

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/my", response_model=PaginatedResponse[WorkOrderRead])
async def list_my_work_orders(
    status: str | None = Query(None, pattern="^(new|assigned|in_progress|verifying|closed)$"),
    controller_serial: str | None = Query(None, description="Серійний № ШУВО (входження)"),
    zone_name: str | None = Query(None, description="Вулиця / зона (входження)"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_engineer),
):
    skip = (page - 1) * page_size

    query = select(WorkOrder).options(*_WO_LOAD).where(WorkOrder.assigned_to == current_user.user_id)
    lum_ids = luminaire_ids(controller_serial, zone_name)
    if lum_ids is not None:
        query = query.where(WorkOrder.incidents.any(Incident.luminaire_id.in_(lum_ids)))

    if status:
        query = query.where(WorkOrder.status == status)

    query = query.order_by(desc(WorkOrder.created_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = []
    for wo in result.scalars().all():
        items.append(_to_read(wo))

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{work_order_id}", response_model=WorkOrderRead)
async def get_work_order(
    work_order_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_engineer),
):
    result = await db.execute(
        select(WorkOrder)
        .options(*_WO_LOAD)
        .where(WorkOrder.work_order_id == work_order_id)
    )
    wo = result.scalar_one_or_none()
    if not wo:
        raise HTTPException(status_code=404, detail="Наряд не знайдено")

    if current_user.role and current_user.role.role_name == "Інженер":
        if wo.assigned_to != current_user.user_id:
            raise HTTPException(status_code=403, detail="Немає доступу до цього наряду")

    return _to_read(wo)


async def _notify_assigned(db: AsyncSession, wo: WorkOrder, by_name: str) -> None:
    wo_id, by = wo.work_order_id, by_name

    def _run(sync_db):
        sync_wo = sync_db.get(WorkOrder, wo_id)
        if sync_wo is not None:
            notify.notify_wo_assigned(sync_db, sync_wo, by)

    await db.run_sync(_run)


async def _request_wo_closure(db: AsyncSession, wo: WorkOrder, user_id: int, note: str | None) -> None:
    if wo.status == "closed":
        raise HTTPException(status_code=400, detail="Наряд уже закрито")
    if wo.status == "verifying":
        raise HTTPException(status_code=400, detail="Наряд уже очікує підтвердження телеметрією")
    try:
        await request_work_order_closure(db, wo, user_id, note)
    except ClosureError as e:
        raise HTTPException(status_code=400, detail=str(e))


async def _cancel_verification(db: AsyncSession, wo: WorkOrder, reason: str) -> None:
    await cancel_work_order_verification(db, wo, reason)


@router.patch("/{work_order_id}", response_model=WorkOrderRead)
async def update_work_order(
    work_order_id: int,
    wo_data: WorkOrderUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(select(WorkOrder).where(WorkOrder.work_order_id == work_order_id))
    wo = result.scalar_one_or_none()
    if not wo:
        raise HTTPException(status_code=404, detail="Наряд не знайдено")

    update_data = wo_data.model_dump(exclude_unset=True)
    new_status = update_data.pop("status", None)
    if new_status == wo.status:
        new_status = None
    if new_status and wo.status == "closed":
        raise HTTPException(status_code=400, detail="Наряд уже закрито")

    newly_assigned = bool(update_data.get("assigned_to")) and update_data["assigned_to"] != wo.assigned_to
    if "assigned_to" in update_data and update_data["assigned_to"]:
        await _get_engineer(db, update_data["assigned_to"])
        if wo.status in ("new", "assigned") and new_status is None:
            new_status = "assigned" if wo.status != "assigned" else None

    for field, value in update_data.items():
        setattr(wo, field, value)

    if new_status in ("closed", "verifying"):
        await _request_wo_closure(db, wo, current_user.user_id, update_data.get("resolution_note"))
    elif new_status is not None:
        if wo.status == "verifying":
            await _cancel_verification(db, wo, f"Запит на закриття скасовано ({current_user.full_name})")
        wo.status = new_status
        await on_work_order_status(db, wo)
    if new_status:
        update_data["status"] = wo.status
    if newly_assigned:
        await db.flush()
        await _notify_assigned(db, wo, current_user.full_name)
    await log_audit(db, current_user.user_id, "update_work_order", "WorkOrder", wo.work_order_id, update_data)
    await db.commit()
    return await _read_work_order(db, wo.work_order_id)


@router.patch("/{work_order_id}/engineer-update", response_model=WorkOrderRead)
async def engineer_update_work_order(
    work_order_id: int,
    wo_data: WorkOrderUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_engineer),
):
    result = await db.execute(select(WorkOrder).where(WorkOrder.work_order_id == work_order_id))
    wo = result.scalar_one_or_none()
    if not wo:
        raise HTTPException(status_code=404, detail="Наряд не знайдено")

    if wo.assigned_to != current_user.user_id:
        raise HTTPException(status_code=403, detail="Цей наряд не призначений вам")
    if wo.status == "closed":
        raise HTTPException(status_code=400, detail="Наряд уже закрито")

    update_data = {k: v for k, v in wo_data.model_dump(exclude_unset=True).items() if k in ("status", "resolution_note")}
    new_status = update_data.get("status")
    if new_status is not None and new_status not in ("in_progress", "closed", "verifying"):
        raise HTTPException(status_code=400, detail="Інженер може встановити тільки in_progress або closed")
    note = update_data.get("resolution_note")

    if new_status in ("closed", "verifying"):
        if not (note or wo.resolution_note):
            raise HTTPException(status_code=400, detail="Для закриття наряду вкажіть примітку про виконані роботи")
        await _request_wo_closure(db, wo, current_user.user_id, note)
    else:
        if note is not None:
            wo.resolution_note = note
        if new_status == "in_progress" and wo.status != "in_progress":
            if wo.status == "verifying":
                await _cancel_verification(db, wo, f"Інженер повернув наряд у роботу ({current_user.full_name})")
            else:
                wo.status = "in_progress"
                await on_work_order_status(db, wo)
    if new_status:
        update_data["status"] = wo.status
    await log_audit(db, current_user.user_id, "engineer_update_work_order", "WorkOrder", wo.work_order_id, update_data)
    await db.commit()
    return await _read_work_order(db, wo.work_order_id)
