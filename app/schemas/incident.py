from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class IncidentBase(BaseModel):
    luminaire_id: int
    incident_type: str
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    measured_value: Optional[float] = None


class IncidentRead(IncidentBase):
    model_config = ConfigDict(from_attributes=True)

    incident_id: int
    threshold_id: Optional[int] = None
    status: str
    detected_at: datetime
    resolved_at: Optional[datetime] = None
    work_order_id: Optional[int] = None
    work_order_size: int = 0
    work_order_status: Optional[str] = None
    work_order_auto: bool = False
    work_order_assigned_to: Optional[int] = None
    work_order_assignee_name: Optional[str] = None
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None
    closure_requested_at: Optional[datetime] = None
    closure_requested_by: Optional[int] = None
    closure_requested_by_name: Optional[str] = None
    closure_note: Optional[str] = None
    verification_note: Optional[str] = None


class IncidentUpdate(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(open|in_progress|verifying|resolved)$")
    note: Optional[str] = Field(default=None, max_length=500)


class ClosureRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)


class ReturnToWork(BaseModel):
    reason: str = Field(min_length=3, max_length=500)