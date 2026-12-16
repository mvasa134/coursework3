from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


REPORT_TYPES = ("energy_savings", "incidents_summary", "luminaire_status", "work_orders_summary", "telemetry_summary")


class ReportCreate(BaseModel):
    report_type: str = Field(pattern="^(" + "|".join(REPORT_TYPES) + ")$")
    period_from: date
    period_to: date
    file_format: str = Field(pattern="^(PDF|Excel)$")


class ReportBase(BaseModel):
    report_type: str = Field(min_length=1, max_length=50)
    period_from: date
    period_to: date
    file_format: str = Field(pattern="^(PDF|Excel)$")


class ReportRead(ReportBase):
    model_config = ConfigDict(from_attributes=True)

    report_id: int
    user_id: int
    file_path: Optional[str] = None
    created_at: datetime