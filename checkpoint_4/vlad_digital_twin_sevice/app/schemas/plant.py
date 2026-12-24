"""Схемы завода и планового обслуживания компонентов."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Region(str, Enum):
    europe = "europe"
    usa = "usa"
    asia_lng = "asia_lng"
    russia = "russia"
    middle_east = "middle_east"
    china = "china"
    india = "india"


class PlantInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    region: Region
    technology: str = "Среднемировой газовый SMR"
    capacity_t_per_day: float = Field(gt=0, le=10_000)
    load_factor: float = Field(default=0.9, gt=0, le=1)
    catalyst_activity: float = Field(default=1.0, gt=0, le=1)
    pressure_kpa: float | None = Field(default=None, gt=0)
    burner_heat_flux: float | None = Field(default=None, gt=0)
    repair_days: dict[str, float] = Field(default_factory=dict)


class ComponentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str = Field(min_length=1, max_length=100)
    initial_operating_hours: float = Field(ge=0)
    service_interval_hours: float = Field(gt=0)
    warning_threshold_hours: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def validate_warning_threshold(self) -> "ComponentInput":
        if self.warning_threshold_hours > self.service_interval_hours:
            raise ValueError("Порог предупреждения не может превышать интервал обслуживания")
        return self


class ComponentResult(BaseModel):
    component_id: str
    expected_operating_hours_at_end: float
    expected_remaining_hours: float
    probability_service_interval_within_horizon: float
    probability_service_warning_within_horizon: float
    interpretation: str
