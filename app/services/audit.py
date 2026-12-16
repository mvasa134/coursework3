import json
from typing import Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.audit_log import AuditLog


async def log_audit(
    db: AsyncSession,
    user_id: Optional[int],
    action_type: str,
    entity_name: Optional[str] = None,
    entity_id: Optional[int] = None,
    details: Optional[dict[str, Any] | str] = None,
) -> None:
    serialized = None
    if details is not None:
        serialized = details if isinstance(details, str) else json.dumps(details, ensure_ascii=False, default=str)

    entry = AuditLog(
        user_id=user_id,
        action_type=action_type,
        entity_name=entity_name,
        entity_id=entity_id,
        details=serialized,
    )
    db.add(entry)