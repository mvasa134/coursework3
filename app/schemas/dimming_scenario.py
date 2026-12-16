from datetime import date, time
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict


class ScenarioRuleBase(BaseModel):
    time_basis: str = Field(default="fixed", pattern="^(fixed|sunset|sunrise)$")
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    offset_min: int = Field(default=0, description="Зміщення від сходу/заходу сонця (хвилини)")
    brightness_pct: int = Field(ge=0, le=100)


class ScenarioRuleCreate(ScenarioRuleBase):
    pass


class ScenarioRuleRead(ScenarioRuleBase):
    model_config = ConfigDict(from_attributes=True)

    rule_id: int
    scenario_id: int


class DimmingScenarioBase(BaseModel):
    scenario_name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = None
    wave_enabled: bool = False
    wave_boost_pct: Optional[int] = Field(default=100, ge=0, le=100, description="Рівень яскравості під час хвилі, %")
    wave_duration_sec: Optional[int] = Field(default=30, gt=0, le=3600, description="Затримка повернення до базового рівня, с")
    wave_luminaires_count: int = Field(default=3, ge=1, le=10, description="Скільки наступних світильників вмикає хвиля (N)")
    is_active: bool = True


class DimmingScenarioCreate(DimmingScenarioBase):
    rules: List[ScenarioRuleCreate] = Field(min_length=1)


class DimmingScenarioUpdate(BaseModel):
    scenario_name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = None
    wave_enabled: Optional[bool] = None
    wave_boost_pct: Optional[int] = Field(default=None, ge=0, le=100)
    wave_duration_sec: Optional[int] = Field(default=None, gt=0, le=3600)
    wave_luminaires_count: Optional[int] = Field(default=None, ge=1, le=10)
    is_active: Optional[bool] = None
    rules: Optional[List[ScenarioRuleCreate]] = None


class DimmingScenarioRead(DimmingScenarioBase):
    model_config = ConfigDict(from_attributes=True)

    scenario_id: int
    created_by: Optional[int] = None
    rules: List[ScenarioRuleRead] = []


class ZoneScenarioBase(BaseModel):
    zone_id: int
    scenario_id: int
    valid_from: date
    valid_to: Optional[date] = None

class ZoneScenarioCreate(ZoneScenarioBase):
    pass


class ZoneScenarioRead(ZoneScenarioBase):
    model_config = ConfigDict(from_attributes=True)

    zone_id: int