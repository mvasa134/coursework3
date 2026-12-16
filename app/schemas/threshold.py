from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict, model_validator


class ThresholdBase(BaseModel):
    parameter_name: str = Field(pattern="^(voltage|current|power|temperature)$")
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    severity: str = Field(pattern="^(low|medium|high|critical)$")
    description: Optional[str] = None


class ThresholdCreate(ThresholdBase):
    @model_validator(mode="after")
    def _range(self):
        if self.min_value is None and self.max_value is None:
            raise ValueError("Задайте мінімальне або максимальне значення")
        if self.min_value is not None and self.max_value is not None and self.min_value > self.max_value:
            raise ValueError("Мінімум не може перевищувати максимум")
        return self


class ThresholdUpdate(BaseModel):
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    severity: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")
    description: Optional[str] = None


class ThresholdRead(ThresholdBase):
    model_config = ConfigDict(from_attributes=True)

    threshold_id: int
    updated_by: Optional[int] = None
    updated_at: datetime