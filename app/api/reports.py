import os

from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.report import Report
from app.models.user import User
from app.schemas.report import ReportCreate, ReportRead
from app.schemas.common import PaginatedResponse, MessageResponse
from app.core.security import require_admin, require_analyst, require_any_auth, get_current_user
from app.services.report_generator import generate_report_file


router = APIRouter(prefix="/reports", tags=["Звіти"])


@router.post("", response_model=ReportRead, status_code=status.HTTP_201_CREATED)
async def create_report(
    report_data: ReportCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_analyst),
):
    if report_data.period_to < report_data.period_from:
        raise HTTPException(status_code=422, detail="Кінець періоду раніше за початок")
    if (report_data.period_to - report_data.period_from).days > 366:
        raise HTTPException(status_code=422, detail="Період звіту — не більше року")
    report = Report(
        **report_data.model_dump(),
        user_id=current_user.user_id,
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)

    try:
        file_path = await run_in_threadpool(
            generate_report_file,
            report_id=report.report_id,
            report_type=report.report_type,
            period_from=report.period_from,
            period_to=report.period_to,
            file_format=report.file_format,
            user_id=current_user.user_id,
        )
        report.file_path = file_path
        await db.commit()
        await db.refresh(report)
    except Exception as exc:
        await db.delete(report)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Не вдалося згенерувати файл звіту: {exc}",
        )

    return ReportRead.model_validate(report)


@router.get("", response_model=PaginatedResponse[ReportRead])
async def list_reports(
    report_type: str | None = Query(None),
    user_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_analyst),
):
    skip = (page - 1) * page_size

    query = select(Report).options(selectinload(Report.user))

    if report_type:
        query = query.where(Report.report_type == report_type)
    if user_id:
        if current_user.role and current_user.role.role_name != "Адміністратор":
            if user_id != current_user.user_id:
                raise HTTPException(status_code=403, detail="Немає доступу до чужих звітів")
        query = query.where(Report.user_id == user_id)
    elif current_user.role and current_user.role.role_name != "Адміністратор":
        query = query.where(Report.user_id == current_user.user_id)

    query = query.order_by(Report.created_at.desc())

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = [ReportRead.model_validate(r) for r in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/{report_id}", response_model=ReportRead)
async def get_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_analyst),
):
    result = await db.execute(
        select(Report).options(selectinload(Report.user)).where(Report.report_id == report_id)
    )
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Звіт не знайдено")

    if current_user.role and current_user.role.role_name != "Адміністратор":
        if report.user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="Немає доступу до цього звіту")

    return ReportRead.model_validate(report)


@router.get("/{report_id}/download")
async def download_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_analyst),
):
    result = await db.execute(select(Report).where(Report.report_id == report_id))
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Звіт не знайдено")

    if current_user.role and current_user.role.role_name != "Адміністратор":
        if report.user_id != current_user.user_id:
            raise HTTPException(status_code=403, detail="Немає доступу до цього звіту")

    if not report.file_path or not os.path.exists(report.file_path):
        raise HTTPException(status_code=404, detail="Файл звіту не знайдено")

    media_type = (
        "application/pdf"
        if report.file_format == "PDF"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    filename = os.path.basename(report.file_path)
    return FileResponse(
        path=report.file_path,
        media_type=media_type,
        filename=filename,
    )


@router.delete("/{report_id}", response_model=MessageResponse)
async def delete_report(
    report_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    result = await db.execute(select(Report).where(Report.report_id == report_id))
    report = result.scalar_one_or_none()
    if not report:
        raise HTTPException(status_code=404, detail="Звіт не знайдено")

    await db.delete(report)
    await db.commit()
    return MessageResponse(message="Запис про звіт видалено")


@router.get("/types/list")
async def list_report_types(
    current_user=Depends(require_analyst),
):
    return {
        "report_types": [
            {"value": "energy_savings", "label": "Економія енергії"},
            {"value": "incidents_summary", "label": "Звіт по аваріях"},
            {"value": "luminaire_status", "label": "Стан світильників"},
            {"value": "work_orders_summary", "label": "Звіт по нарядах"},
            {"value": "telemetry_summary", "label": "Телеметрія (агрегована)"},
        ],
        "formats": ["PDF", "Excel"],
    }