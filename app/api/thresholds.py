from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.threshold import Threshold
from app.schemas.threshold import ThresholdCreate, ThresholdRead, ThresholdUpdate
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_any_auth


router = APIRouter(prefix="/thresholds", tags=["Пороги діагностики"])


@router.post("", response_model=ThresholdRead, status_code=status.HTTP_201_CREATED)
async def create_threshold(
    threshold_data: ThresholdCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    threshold = Threshold(
        **threshold_data.model_dump(),
        updated_by=current_user.user_id,
    )
    db.add(threshold)
    await db.commit()
    await db.refresh(threshold)
    return ThresholdRead.model_validate(threshold)


@router.get("", response_model=PaginatedResponse[ThresholdRead])
async def list_thresholds(
    parameter_name: str | None = Query(None, pattern="^(voltage|current|power|temperature)$"),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    skip = (page - 1) * page_size

    query = select(Threshold)

    if parameter_name:
        query = query.where(Threshold.parameter_name == parameter_name)
    if severity:
        query = query.where(Threshold.severity == severity)

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size).order_by(Threshold.parameter_name, Threshold.severity))
    items = [ThresholdRead.model_validate(t) for t in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{threshold_id}", response_model=ThresholdRead)
async def get_threshold(
    threshold_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Threshold).where(Threshold.threshold_id == threshold_id))
    threshold = result.scalar_one_or_none()
    if not threshold:
        raise HTTPException(status_code=404, detail="Поріг не знайдено")
    return ThresholdRead.model_validate(threshold)


@router.patch("/{threshold_id}", response_model=ThresholdRead)
async def update_threshold(
    threshold_id: int,
    threshold_data: ThresholdUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Threshold).where(Threshold.threshold_id == threshold_id))
    threshold = result.scalar_one_or_none()
    if not threshold:
        raise HTTPException(status_code=404, detail="Поріг не знайдено")

    update_data = threshold_data.model_dump(exclude_unset=True)
    update_data["updated_by"] = current_user.user_id
    update_data["updated_at"] = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)

    for field, value in update_data.items():
        setattr(threshold, field, value)
    lo, hi = threshold.min_value, threshold.max_value
    if lo is None and hi is None:
        raise HTTPException(status_code=400, detail="Задайте мінімальне або максимальне значення")
    if lo is not None and hi is not None and float(lo) > float(hi):
        raise HTTPException(status_code=400, detail="Мінімум не може перевищувати максимум")

    await db.commit()
    await db.refresh(threshold)
    return ThresholdRead.model_validate(threshold)


@router.delete("/{threshold_id}", response_model=MessageResponse)
async def delete_threshold(
    threshold_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Threshold).where(Threshold.threshold_id == threshold_id))
    threshold = result.scalar_one_or_none()
    if not threshold:
        raise HTTPException(status_code=404, detail="Поріг не знайдено")

    await db.delete(threshold)
    await db.commit()
    return MessageResponse(message="Поріг видалено")