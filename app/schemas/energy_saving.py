from datetime import date
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class EnergySavingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    saving_id: int
    zone_id: int
    period_date: date
    actual_kwh: float
    baseline_kwh: float
    co2_saved_kg: float
    savings_kwh: float

    @property
    def savings_percent(self) -> float:
        if self.baseline_kwh == 0:
            return 0.0
        return (self.savings_kwh / self.baseline_kwh) * 100


class EnergySavingAggregate(BaseModel):
    zone_id: int
    zone_name: str
    period_from: date
    period_to: date
    total_actual_kwh: float
    total_baseline_kwh: float
    total_savings_kwh: float
    total_co2_saved_kg: float
    avg_savings_percent: float
    days_count: int