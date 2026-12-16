from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class ControllerBase(BaseModel):
    zone_id: int
    serial_number: str = Field(min_length=1, max_length=50)
    ip_address: Optional[str] = Field(default=None, max_length=45)
    firmware_version: Optional[str] = Field(default=None, max_length=30)
    is_simulator: bool = False


class ControllerCreate(ControllerBase):
    pass


class ControllerUpdate(BaseModel):
    zone_id: Optional[int] = None
    ip_address: Optional[str] = Field(default=None, max_length=45)
    firmware_version: Optional[str] = Field(default=None, max_length=30)
    status: Optional[str] = Field(default=None, pattern="^(online|offline)$")
    is_simulator: Optional[bool] = None


class ControllerRead(ControllerBase):
    model_config = ConfigDict(from_attributes=True)

    controller_id: int
    status: str
    last_seen_at: Optional[datetime] = None
    installed_at: Optional[date] = None
    zone_name: Optional[str] = None