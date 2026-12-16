from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class BrightnessCommandBase(BaseModel):
    luminaire_id: int
    brightness_pct: int = Field(ge=0, le=100)
    source: str = Field(pattern="^(schedule|wave|manual)$")
    priority: int = Field(default=1, ge=0, le=10)


class BrightnessCommandCreate(BrightnessCommandBase):
    user_id: Optional[int] = None


class BrightnessCommandRead(BrightnessCommandBase):
    model_config = ConfigDict(from_attributes=True)

    command_id: int
    user_id: Optional[int] = None
    status: str
    created_at: datetime
    executed_at: Optional[datetime] = None
    controller_serial: Optional[str] = None
    zone_name: Optional[str] = None