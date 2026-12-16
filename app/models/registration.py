from typing import List, Optional
from pydantic import BaseModel, Field


class LuminaireReg(BaseModel):
    position_no: int = Field(ge=1)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    rated_power_w: float = Field(gt=0)


class SensorReg(BaseModel):
    """Датчик, прив'язаний до світильника контролера (за position_no)."""

    sensor_type: str = Field(pattern="^(motion|light)$")
    position_no: int = Field(ge=1)


class DeviceRegistration(BaseModel):
    serial_number: str = Field(min_length=1, max_length=50)
    zone: str = Field(min_length=1, max_length=100)
    firmware_version: Optional[str] = Field(default=None, max_length=30)
    ip_address: Optional[str] = Field(default=None, max_length=45)
    luminaires: List[LuminaireReg] = Field(min_length=1, max_length=500)
    sensors: List[SensorReg] = Field(default_factory=list, max_length=1000)