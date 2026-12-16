from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List


class SensorEventBase(BaseModel):
    sensor_id: int
    reading_value: float = Field(ge=0, description="1/0 для motion, люкси для light")


class SensorEventCreate(SensorEventBase):
    recorded_at: Optional[datetime] = None


class SensorEventRead(SensorEventBase):
    model_config = ConfigDict(from_attributes=True)

    event_id: int
    recorded_at: datetime