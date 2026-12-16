"""API маршрути для сценаріїв димування."""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from app.services.audit import log_audit
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.dimming_scenario import DimmingScenario, ScenarioRule, ZoneScenario
from app.models.zone import Zone
from app.schemas.dimming_scenario import (
    DimmingScenarioCreate,
    DimmingScenarioRead,
    DimmingScenarioUpdate,
    ScenarioRuleCreate,
    ScenarioRuleRead,
    ZoneScenarioCreate,
    ZoneScenarioRead,
)
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_dispatcher, require_analyst, require_any_auth


router = APIRouter(prefix="/dimming-scenarios", tags=["Сценарії димування"])


@router.post("", response_model=DimmingScenarioRead, status_code=status.HTTP_201_CREATED)
async def create_scenario(
    scenario_data: DimmingScenarioCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    existing = await db.execute(
        select(DimmingScenario).where(DimmingScenario.scenario_name == scenario_data.scenario_name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Сценарій з такою назвою вже існує")

    rules_data = scenario_data.rules
    scenario_dict = scenario_data.model_dump(exclude={"rules"})
    scenario_dict["created_by"] = current_user.user_id

    scenario = DimmingScenario(**scenario_dict)
    db.add(scenario)
    await db.flush()

    for rule_data in rules_data:
        rule = ScenarioRule(scenario_id=scenario.scenario_id, **rule_data.model_dump())
        db.add(rule)

    await db.commit()
    await db.refresh(scenario)

    result = await db.execute(
        select(DimmingScenario)
        .options(selectinload(DimmingScenario.rules))
        .where(DimmingScenario.scenario_id == scenario.scenario_id)
    )
    scenario_with_rules = result.scalar_one()
    return DimmingScenarioRead.model_validate(scenario_with_rules)


@router.get("", response_model=PaginatedResponse[DimmingScenarioRead])
async def list_scenarios(
    is_active: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(DimmingScenario).options(selectinload(DimmingScenario.rules))

    if is_active is not None:
        query = query.where(DimmingScenario.is_active == is_active)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size).order_by(DimmingScenario.scenario_name))
    scenarios = [DimmingScenarioRead.model_validate(s) for s in result.scalars().all()]

    return PaginatedResponse.create(scenarios, total, page, page_size)


@router.get("/{scenario_id:int}", response_model=DimmingScenarioRead)
async def get_scenario(
    scenario_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    result = await db.execute(
        select(DimmingScenario)
        .options(selectinload(DimmingScenario.rules))
        .where(DimmingScenario.scenario_id == scenario_id)
    )
    scenario = result.scalar_one_or_none()
    if not scenario:
        raise HTTPException(status_code=404, detail="Сценарій не знайдено")
    return DimmingScenarioRead.model_validate(scenario)


@router.patch("/{scenario_id:int}", response_model=DimmingScenarioRead)
async def update_scenario(
    scenario_id: int,
    scenario_data: DimmingScenarioUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(
        select(DimmingScenario)
        .options(selectinload(DimmingScenario.rules))
        .where(DimmingScenario.scenario_id == scenario_id)
    )
    scenario = result.scalar_one_or_none()
    if not scenario:
        raise HTTPException(status_code=404, detail="Сценарій не знайдено")

    update_data = scenario_data.model_dump(exclude_unset=True, exclude={"rules"})

    if scenario_data.rules is not None:
        for rule in scenario.rules:
            await db.delete(rule)
        for rule_data in scenario_data.rules:
            rule = ScenarioRule(scenario_id=scenario_id, **rule_data.model_dump())
            db.add(rule)

    for field, value in update_data.items():
        setattr(scenario, field, value)

    await db.commit()
    await db.refresh(scenario)

    result = await db.execute(
        select(DimmingScenario)
        .options(selectinload(DimmingScenario.rules))
        .where(DimmingScenario.scenario_id == scenario_id)
    )
    return DimmingScenarioRead.model_validate(result.scalar_one())


@router.delete("/{scenario_id:int}", response_model=MessageResponse)
async def delete_scenario(
    scenario_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    result = await db.execute(select(DimmingScenario).where(DimmingScenario.scenario_id == scenario_id))
    scenario = result.scalar_one_or_none()
    if not scenario:
        raise HTTPException(status_code=404, detail="Сценарій не знайдено")

    n_assign = (await db.execute(
        select(func.count()).select_from(ZoneScenario).where(ZoneScenario.scenario_id == scenario_id)
    )).scalar_one()
    if n_assign:
        raise HTTPException(status_code=409, detail=f"Сценарій призначено {n_assign} зонам — спочатку зніміть призначення.")
    await log_audit(db, current_user.user_id, "delete", "DimmingScenario", scenario_id, {"name": scenario.scenario_name})
    await db.delete(scenario)
    await db.commit()
    return MessageResponse(message="Сценарій видалено")


@router.post("/zone-assignments", response_model=ZoneScenarioRead, status_code=status.HTTP_201_CREATED)
async def assign_scenario_to_zone(
    assignment: ZoneScenarioCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    zone_result = await db.execute(select(Zone).where(Zone.zone_id == assignment.zone_id))
    if not zone_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Зону не знайдено")

    scenario_result = await db.execute(
        select(DimmingScenario).where(DimmingScenario.scenario_id == assignment.scenario_id)
    )
    if not scenario_result.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Сценарій не знайдено")

    existing = await db.execute(
        select(ZoneScenario).where(
            ZoneScenario.zone_id == assignment.zone_id,
            ZoneScenario.scenario_id == assignment.scenario_id,
            ZoneScenario.valid_from == assignment.valid_from,
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Таке призначення вже існує")

    zone_scenario = ZoneScenario(**assignment.model_dump())
    db.add(zone_scenario)
    await db.commit()
    await db.refresh(zone_scenario)
    return ZoneScenarioRead.model_validate(zone_scenario)


@router.get("/zone-assignments", response_model=PaginatedResponse[ZoneScenarioRead])
async def list_zone_assignments(
    zone_id: int | None = Query(None),
    scenario_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_any_auth),
):
    skip = (page - 1) * page_size

    query = select(ZoneScenario).options(
        selectinload(ZoneScenario.zone),
        selectinload(ZoneScenario.scenario),
    )

    if zone_id:
        query = query.where(ZoneScenario.zone_id == zone_id)
    if scenario_id:
        query = query.where(ZoneScenario.scenario_id == scenario_id)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size).order_by(ZoneScenario.valid_from.desc()))
    items = [ZoneScenarioRead.model_validate(zs) for zs in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.delete("/zone-assignments/{zone_id}/{scenario_id}/{valid_from}", response_model=MessageResponse)
async def delete_zone_assignment(
    zone_id: int,
    scenario_id: int,
    valid_from: str,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_dispatcher),
):
    from datetime import date
    try:
        valid_from_date = date.fromisoformat(valid_from)
    except ValueError:
        raise HTTPException(status_code=400, detail="Неправильний формат дати (YYYY-MM-DD)")

    result = await db.execute(
        select(ZoneScenario).where(
            ZoneScenario.zone_id == zone_id,
            ZoneScenario.scenario_id == scenario_id,
            ZoneScenario.valid_from == valid_from_date,
        )
    )
    assignment = result.scalar_one_or_none()
    if not assignment:
        raise HTTPException(status_code=404, detail="Призначення не знайдено")

    await db.delete(assignment)
    await db.commit()
    return MessageResponse(message="Призначення видалено")