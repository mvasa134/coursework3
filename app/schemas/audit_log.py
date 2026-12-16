from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class AuditLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    audit_id: int
    user_id: Optional[int] = None
    action_type: str
    entity_name: Optional[str] = None
    entity_id: Optional[int] = None
    details: Optional[str] = None
    created_at: datetime