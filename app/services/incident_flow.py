from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.luminaire import Luminaire
from app.models.work_order import WorkOrder

OPEN_INCIDENT = ("open", "in_progress", "verifying")
OPEN_WORK_ORDER = ("new", "assigned", "in_progress")
MAX_WORK_ORDER_INCIDENTS = 50


class ClosureError(ValueError):
    """Недопустимий перехід статусу аварії."""


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _short(text: Optional[str], n: int = 500) -> Optional[str]:
    return text[:n] if text else text


def rollup_work_order(wo: Optional[WorkOrder], incidents: list[Incident], now: Optional[datetime] = None,
                      note: Optional[str] = None) -> Optional[str]:
    """Привести статус наряду у відповідність до його аварій. Повертає новий статус або None (без змін)."""
    if wo is None or wo.status == "closed" or not incidents:
        return None
    unresolved = [i for i in incidents if i.status != "resolved"]
    if not unresolved:
        wo.status, wo.closed_at = "closed", now or _now()
        if note and not wo.resolution_note:
            wo.resolution_note = note
        return "closed"
    if all(i.status == "verifying" for i in unresolved):
        if wo.status != "verifying":
            wo.status = "verifying"
            return "verifying"
        return None
    if wo.status == "verifying":
        wo.status = "in_progress"
        return "in_progress"
    return None


def _start_incident(inc: Incident, wo_status: str) -> None:
    """Аварія потрапила в наряд: якщо наряд уже в роботі — і аварія в роботі."""
    if inc.status == "open" and wo_status in ("in_progress", "verifying"):
        inc.status = "in_progress"


async def work_order_incidents(db: AsyncSession, work_order_id: int) -> list[Incident]:
    res = await db.execute(select(Incident).where(Incident.work_order_id == work_order_id).order_by(Incident.incident_id))
    return list(res.scalars().all())


async def _work_order_of(db: AsyncSession, inc: Incident) -> Optional[WorkOrder]:
    if not inc.work_order_id:
        return None
    return await db.get(WorkOrder, inc.work_order_id)


async def rollup(db: AsyncSession, wo: Optional[WorkOrder], note: Optional[str] = None) -> Optional[str]:
    if wo is None:
        return None
    await db.flush()
    return rollup_work_order(wo, await work_order_incidents(db, wo.work_order_id), note=note)


async def request_closure(db: AsyncSession, inc: Incident, user_id: int, note: Optional[str],
                          do_rollup: bool = True) -> None:
    if inc.status == "resolved":
        raise ClosureError("Аварію вже закрито")
    if inc.status == "verifying":
        raise ClosureError("Запит на закриття вже очікує підтвердження телеметрією")
    inc.status = "verifying"
    inc.closure_requested_at = _now()
    inc.closure_requested_by = user_id
    inc.closure_note = _short(note)
    inc.verification_note = None
    if do_rollup:
        wo = await _work_order_of(db, inc)
        if wo is not None and note:
            wo.resolution_note = note
        await rollup(db, wo)
    await db.flush()


async def return_to_work(db: AsyncSession, inc: Incident, reason: str, do_rollup: bool = True) -> None:
    if inc.status != "verifying":
        raise ClosureError("Аварія не очікує підтвердження закриття")
    inc.status = "in_progress"
    inc.verification_note = _short(reason)
    if do_rollup:
        await rollup(db, await _work_order_of(db, inc))
    await db.flush()


async def force_resolve(db: AsyncSession, inc: Incident, note: str) -> None:
    if inc.status == "resolved":
        raise ClosureError("Аварію вже закрито")
    inc.status, inc.resolved_at = "resolved", _now()
    inc.verification_note = _short(f"Закрито примусово без підтвердження телеметрією: {note}")
    await rollup(db, await _work_order_of(db, inc), note=note)
    await db.flush()
    await refresh_luminaire_state(db, inc.luminaire_id)


async def request_work_order_closure(db: AsyncSession, wo: WorkOrder, user_id: int, note: Optional[str]) -> int:
    if note:
        wo.resolution_note = note
    incidents = await work_order_incidents(db, wo.work_order_id)
    n = 0
    for inc in incidents:
        if inc.status in ("open", "in_progress"):
            await request_closure(db, inc, user_id, note or wo.resolution_note, do_rollup=False)
            n += 1
    if not any(i.status != "resolved" for i in incidents):
        rollup_work_order(wo, incidents, note=note)
    else:
        wo.status = "verifying"
        rollup_work_order(wo, incidents)
    for lid in {i.luminaire_id for i in incidents}:
        await refresh_luminaire_state(db, lid)
    await db.flush()
    return n


async def cancel_work_order_verification(db: AsyncSession, wo: WorkOrder, reason: str) -> None:
    for inc in await work_order_incidents(db, wo.work_order_id):
        if inc.status == "verifying":
            await return_to_work(db, inc, reason, do_rollup=False)
    wo.status = "in_progress"
    await on_work_order_status(db, wo)


async def on_work_order_status(db: AsyncSession, wo: WorkOrder) -> None:
    incidents = await work_order_incidents(db, wo.work_order_id)
    if wo.status == "in_progress":
        for inc in incidents:
            if inc.status in ("open", "verifying"):
                if inc.status == "verifying" and inc.closure_requested_at and not inc.verification_note:
                    inc.verification_note = "Запит на закриття скасовано: наряд повернуто в роботу"
                inc.status = "in_progress"
    await db.flush()
    for lid in {i.luminaire_id for i in incidents}:
        await refresh_luminaire_state(db, lid)


async def attach_incidents(db: AsyncSession, wo: WorkOrder, incidents: list[Incident]) -> None:
    if wo.status == "closed":
        raise ClosureError("Наряд уже закрито")
    for inc in incidents:
        inc.work_order_id = wo.work_order_id
        _start_incident(inc, wo.status)
    await rollup(db, wo)
    await db.flush()


async def detach_incident(db: AsyncSession, wo: WorkOrder, inc: Incident) -> None:
    inc.work_order_id = None
    if inc.status in ("in_progress", "verifying"):
        inc.status = "open"
        inc.verification_note = _short("Вилучено з наряду №%d" % wo.work_order_id)
    await rollup(db, wo)
    await db.flush()
    await refresh_luminaire_state(db, inc.luminaire_id)


async def on_incident_status(db: AsyncSession, inc: Incident, note: Optional[str] = None) -> None:
    await rollup(db, await _work_order_of(db, inc))
    await db.flush()
    await refresh_luminaire_state(db, inc.luminaire_id)


async def refresh_luminaire_state(db: AsyncSession, luminaire_id: int) -> None:
    has_open = (
        await db.execute(
            select(Incident.incident_id).where(
                Incident.luminaire_id == luminaire_id, Incident.status.in_(OPEN_INCIDENT)
            ).limit(1)
        )
    ).first()
    await db.execute(
        update(Luminaire)
        .where(Luminaire.luminaire_id == luminaire_id, Luminaire.state != "no_link")
        .values(state="alarm" if has_open else "normal")
    )


def _rollup_sync(db: Session, wo: Optional[WorkOrder], note: Optional[str] = None) -> Optional[str]:
    if wo is None:
        return None
    db.flush()
    incidents = db.query(Incident).filter(Incident.work_order_id == wo.work_order_id).all()
    return rollup_work_order(wo, incidents, note=note)


def work_order_of_sync(db: Session, inc: Incident) -> Optional[WorkOrder]:
    return db.get(WorkOrder, inc.work_order_id) if inc.work_order_id else None


def resolve_incident_sync(db: Session, inc: Incident, note: str) -> Optional[WorkOrder]:
    inc.status, inc.resolved_at = "resolved", _now()
    inc.verification_note = _short(note)
    wo = work_order_of_sync(db, inc)
    _rollup_sync(db, wo, note=note)
    return wo


def reject_closure_sync(db: Session, inc: Incident, reason: str) -> Optional[WorkOrder]:
    inc.status = "in_progress"
    inc.verification_note = _short(reason)
    wo = work_order_of_sync(db, inc)
    _rollup_sync(db, wo)
    return wo


def find_group_work_order_sync(db: Session, luminaire: Luminaire) -> Optional[WorkOrder]:
    return (
        db.query(WorkOrder)
        .join(Incident, Incident.work_order_id == WorkOrder.work_order_id)
        .join(Luminaire, Luminaire.luminaire_id == Incident.luminaire_id)
        .filter(
            Luminaire.controller_id == luminaire.controller_id,
            WorkOrder.status.in_(OPEN_WORK_ORDER),
            Incident.status != "resolved",
        )
        .order_by(WorkOrder.created_at.desc())
        .first()
    )


def refresh_luminaire_state_sync(db: Session, luminaire_id: int) -> None:
    db.flush()
    has_open = (
        db.query(Incident.incident_id)
        .filter(Incident.luminaire_id == luminaire_id, Incident.status.in_(OPEN_INCIDENT))
        .first()
    )
    db.query(Luminaire).filter(Luminaire.luminaire_id == luminaire_id, Luminaire.state != "no_link").update(
        {Luminaire.state: "alarm" if has_open else "normal"}, synchronize_session=False
    )
