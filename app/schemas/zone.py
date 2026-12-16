from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class ZoneBase(BaseModel):
    zone_name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    mode: str = Field(default="normal", pattern="^(normal|holiday|curfew)$")
    mode_until: Optional[datetime] = None
    min_brightness_pct: int = Field(default=10, ge=0, le=100)
    autonomous_mode: bool = Field(default=False)
    safe_brightness_pct: int = Field(default=100, ge=0, le=100)


class ZoneCreate(ZoneBase):
    pass


class ZoneUpdate(BaseModel):
    zone_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = None
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    mode: Optional[str] = Field(default=None, pattern="^(normal|holiday|curfew)$")
    mode_until: Optional[datetime] = None
    min_brightness_pct: Optional[int] = Field(default=None, ge=0, le=100)
    autonomous_mode: Optional[bool] = None
    safe_brightness_pct: Optional[int] = Field(default=None, ge=0, le=100)


class ZoneRead(ZoneBase):
    model_config = ConfigDict(from_attributes=True)

    zone_id: int