from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict, model_validator


class WorkOrderBase(BaseModel):
    assigned_to: Optional[int] = None
    description: Optional[str] = None


class WorkOrderCreate(WorkOrderBase):
    incident_id: Optional[int] = None
    incident_ids: List[int] = Field(default_factory=list, max_length=50)
    @model_validator(mode="after")
    def _merge_ids(self):
        ids = list(self.incident_ids)
        if self.incident_id is not None and self.incident_id not in ids:
            ids.insert(0, self.incident_id)
        self.incident_ids = list(dict.fromkeys(ids))
        if not self.incident_ids:
            raise ValueError("Вкажіть хоча б одну аварію (incident_ids)")
        return self


class WorkOrderIncidentsAdd(BaseModel):
    incident_ids: List[int] = Field(min_length=1, max_length=50)


class WorkOrderIncident(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    incident_id: int
    incident_type: str
    severity: str
    status: str
    detected_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    verification_note: Optional[str] = None
    luminaire_id: Optional[int] = None
    position_no: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    controller_serial: Optional[str] = None


class WorkOrderUpdate(BaseModel):
    assigned_to: Optional[int] = None
    status: Optional[str] = Field(default=None, pattern="^(new|assigned|in_progress|verifying|closed)$")
    resolution_note: Optional[str] = None


class WorkOrderRead(WorkOrderBase):
    model_config = ConfigDict(from_attributes=True)
    work_order_id: int
    incident_id: Optional[int] = None
    incident_ids: List[int] = []
    incidents: List[WorkOrderIncident] = []
    incidents_total: int = 0
    incidents_open: int = 0
    created_by: Optional[int] = None
    status: str
    resolution_note: Optional[str] = None
    created_at: datetime
    closed_at: Optional[datetime] = None
    is_auto: bool = False
    assignee_name: Optional[str] = None
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None
    luminaire_id: Optional[int] = None
    position_no: Optional[int] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    incident_type: Optional[str] = None
    severity: Optional[str] = None


class EngineerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    full_name: str
    login: str