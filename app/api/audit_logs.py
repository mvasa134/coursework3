from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.schemas.audit_log import AuditLogRead
from app.schemas.common import PaginatedResponse
from app.core.security import require_admin, require_any_auth


router = APIRouter(prefix="/audit-logs", tags=["Журнал аудиту"])


@router.get("", response_model=PaginatedResponse[AuditLogRead])
async def list_audit_logs(
    user_id: int | None = Query(None),
    action_type: str | None = Query(None),
    entity_name: str | None = Query(None),
    from_time: str | None = Query(None, description="ISO 8601 datetime"),
    to_time: str | None = Query(None, description="ISO 8601 datetime"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    """Список записів журналу аудиту (тільки адміністратор)."""
    skip = (page - 1) * page_size

    query = select(AuditLog).options(selectinload(AuditLog.user))

    if user_id:
        query = query.where(AuditLog.user_id == user_id)
    if action_type:
        query = query.where(AuditLog.action_type == action_type)
    if entity_name:
        query = query.where(AuditLog.entity_name == entity_name)
    if from_time:
        from datetime import datetime
        query = query.where(AuditLog.created_at >= datetime.fromisoformat(from_time))
    if to_time:
        from datetime import datetime
        query = query.where(AuditLog.created_at <= datetime.fromisoformat(to_time))

    query = query.order_by(desc(AuditLog.created_at))

    total = (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    result = await db.execute(query.offset(skip).limit(page_size))
    items = [AuditLogRead.model_validate(a) for a in result.scalars().all()]

    return PaginatedResponse.create(items, total, page, page_size)


@router.get("/stats/summary")
async def audit_logs_summary(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_admin),
):
    from sqlalchemy import case

    actions_query = select(
        AuditLog.action_type,
        func.count(AuditLog.audit_id).label("count"),
    ).group_by(AuditLog.action_type).order_by(func.count(AuditLog.audit_id).desc()).limit(10)
    actions_result = await db.execute(actions_query)
    top_actions = {row.action_type: row.count for row in actions_result}

    users_query = select(
        User.login,
        User.full_name,
        func.count(AuditLog.audit_id).label("count"),
    ).join(AuditLog, AuditLog.user_id == User.user_id, isouter=True).group_by(User.user_id, User.login, User.full_name).order_by(func.count(AuditLog.audit_id).desc()).limit(10)
    users_result = await db.execute(users_query)
    top_users = [{"login": row.login, "name": row.full_name, "actions": row.count} for row in users_result]

    total_logs = (await db.execute(select(func.count(AuditLog.audit_id)))).scalar_one()

    return {
        "total_logs": total_logs,
        "top_actions": top_actions,
        "top_users": top_users,
    }