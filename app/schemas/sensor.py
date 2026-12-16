from datetime import date
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class SensorBase(BaseModel):
    controller_id: int
    luminaire_id: Optional[int] = None
    sensor_type: str = Field(pattern="^(motion|light)$")
    is_active: bool = True


class SensorCreate(SensorBase):
    pass


class SensorUpdate(BaseModel):
    controller_id: Optional[int] = None
    luminaire_id: Optional[int] = None
    sensor_type: Optional[str] = Field(default=None, pattern="^(motion|light)$")
    is_active: Optional[bool] = None


class SensorRead(SensorBase):
    model_config = ConfigDict(from_attributes=True)

    sensor_id: int
    installed_at: Optional[date] = None
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None