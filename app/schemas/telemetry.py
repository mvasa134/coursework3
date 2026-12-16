from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict


class TelemetryBase(BaseModel):
    luminaire_id: int
    voltage_v: float = Field(ge=0, le=500)
    current_a: float = Field(ge=0)
    power_w: float = Field(ge=0)
    brightness_pct: int = Field(ge=0, le=100)
    temperature_c: Optional[float] = Field(default=None, ge=-60, le=150)
    cos_phi: Optional[float] = Field(default=None, ge=0, le=1, description="Коефіцієнт потужності cosφ (0..1)")


class TelemetryCreate(TelemetryBase):
    measured_at: Optional[datetime] = None


class TelemetryRead(TelemetryBase):
    model_config = ConfigDict(from_attributes=True)

    telemetry_id: int
    measured_at: datetime
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None


class TelemetryBulkCreate(BaseModel):
    items: List[TelemetryCreate] = Field(min_length=1, max_length=1000)