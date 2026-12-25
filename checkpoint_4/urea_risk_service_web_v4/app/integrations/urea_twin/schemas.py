"""Входные и выходные структуры суточного двойника."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Region(str, Enum):
    europe = "europe"
    usa = "usa"
    middle_east = "middle_east"
    russia = "russia"
    china = "china"
    india = "india"


class FailureType(str, Enum):
    catalyst_aging = "catalyst_aging"
    pressure_drop = "pressure_drop"
    heat_loss = "heat_loss"


class RepairDays(BaseModel):
    model_config = ConfigDict(extra="forbid")

    failure_type: FailureType
    days: float = Field(gt=0, le=120)


class PlantConfig(BaseModel):
    """Параметры завода, необходимые суточному генератору."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    region: Region
    capacity_t_per_day: float = Field(gt=0, le=10_000)
    load_factor: float = Field(default=0.9, gt=0, le=1)
    catalyst_activity: float = Field(default=1.0, gt=0, le=1)
    pressure_kpa: float | None = Field(
        default=None,
        gt=0,
        description="Давление синтеза аммиака. Если не задано, используется номинальный режим.",
    )
    burner_heat_flux: float | None = Field(default=None, gt=0)
    gas_consumption_mmbtu_per_t: float | None = Field(default=None, gt=0)
    export_route: str = Field(min_length=1, max_length=100)
    repair_days: list[RepairDays] | None = None

    @model_validator(mode="after")
    def validate_unique_repair_types(self) -> "PlantConfig":
        if self.repair_days is not None:
            values = [item.failure_type for item in self.repair_days]
            if len(values) != len(set(values)):
                raise ValueError("Для каждого типа сбоя допускается только одна длительность ремонта")
        return self

    @property
    def ammonia_pressure_atm(self) -> float:
        if self.pressure_kpa is None:
            return 217.0
        return float(self.pressure_kpa / 101.325)

    @property
    def effective_burner_heat_flux(self) -> float:
        if self.burner_heat_flux is None:
            return 6_000_000.0
        return float(self.burner_heat_flux)

    @property
    def effective_daily_output_t(self) -> float:
        return float(self.capacity_t_per_day * self.load_factor)


class FailureEvent(BaseModel):
    """Одно событие внутри сценария. Дни начинаются с единицы."""

    simulation_index: int = Field(ge=0)
    failure_type: FailureType
    start_day: int = Field(ge=1)
    degradation_days: int = Field(ge=1)
    repair_start_day: int = Field(ge=1)
    repair_days: float = Field(gt=0, le=120)
    observed_repair_days: float = Field(ge=0)
    end_day: float = Field(ge=1)
    severity: float = Field(ge=0)
    min_availability: float = Field(ge=0, le=1)
    lost_tonnes: float = Field(ge=0)


@dataclass(slots=True)
class SimulationResult:
    """Результат быстрого расчета сценариев."""

    availability: np.ndarray
    events: list[FailureEvent]
    horizon_days: int
    n_simulations: int
    seed: int | None
    model_version: str
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        expected_shape = (self.n_simulations, self.horizon_days)
        if self.availability.shape != expected_shape:
            raise ValueError(f"Неверная форма матрицы: {self.availability.shape}, ожидалась {expected_shape}")
        if not np.isfinite(self.availability).all():
            raise ValueError("Матрица доступности содержит нечисловые значения")
        if not ((self.availability >= 0).all() and (self.availability <= 1).all()):
            raise ValueError("Доступность должна находиться в интервале от нуля до единицы")
