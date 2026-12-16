from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class LuminaireBase(BaseModel):
    controller_id: int
    position_no: int = Field(ge=1)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    rated_power_w: float = Field(gt=0)
    current_brightness_pct: int = Field(default=0, ge=0, le=100)
    phase: int = Field(default=1, ge=1, le=3, description="Фаза живлення ШУВО (1–3)")
    state: str = Field(default="normal", pattern="^(normal|alarm|no_link)$")


class LuminaireCreate(LuminaireBase):
    pass



class LuminaireUpdate(BaseModel):
    controller_id: Optional[int] = None
    position_no: Optional[int] = Field(default=None, ge=1)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    rated_power_w: Optional[float] = Field(default=None, gt=0)
    current_brightness_pct: Optional[int] = Field(default=None, ge=0, le=100)
    phase: Optional[int] = Field(default=None, ge=1, le=3)
    state: Optional[str] = Field(default=None, pattern="^(normal|alarm|no_link)$")


class LuminaireRead(LuminaireBase):
    model_config = ConfigDict(from_attributes=True)
    luminaire_id: int
    installed_at: Optional[date] = None
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None


class LuminaireStatus(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    luminaire_id: int
    position_no: Optional[int] = None
    controller_id: Optional[int] = None
    zone_id: Optional[int] = None
    zone_name: str
    controller_serial: str
    latitude: float
    longitude: float
    current_brightness_pct: int
    state: str
    controller_status: str