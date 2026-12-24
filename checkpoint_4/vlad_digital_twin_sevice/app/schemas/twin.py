"""Схемы отдельного запуска суточного цифрового двойника."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.plant import ComponentInput, ComponentResult, PlantInput


class TwinSimulationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plant: PlantInput
    horizon_days: int = Field(default=90, ge=1, le=90)
    n_simulations: int = Field(default=1000, ge=1, le=10_000)
    seed: int | None = Field(default=20261214, ge=0)
    components: list[ComponentInput] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_repair_days(self) -> "TwinSimulationRequest":
        allowed = {"catalyst_aging", "heat_loss", "pressure_drop"}
        unknown = set(self.plant.repair_days) - allowed
        if unknown:
            raise ValueError(f"Неизвестные типы сбоев: {sorted(unknown)}")
        if any(value <= 0 or value > 120 for value in self.plant.repair_days.values()):
            raise ValueError("Ремонт должен длиться больше нуля и не больше 120 суток")
        return self


class OperatingPoint(BaseModel):
    catalyst_activity: float
    ammonia_pressure_atm: float
    burner_heat_flux: float


class FailureModelParameters(BaseModel):
    annual_event_rate: float
    severity_min: float
    severity_max: float
    degradation_days_min: int
    degradation_days_max: int
    default_repair_days: float
    accident_sensor: str
    accident_threshold: float
    accident_direction: str


class FailureModels(BaseModel):
    catalyst_aging: FailureModelParameters
    heat_loss: FailureModelParameters
    pressure_drop: FailureModelParameters


class ResponseGrid(BaseModel):
    catalyst_activity: list[float]
    pressure_atm: list[float]
    burner_heat_flux: list[float]
    outputs: list[str]


class SimulationParameters(BaseModel):
    max_events_per_scenario: int
    accident_path_points: int
    availability_dtype: str


class TwinParametersResponse(BaseModel):
    model_version: str
    time_step_days: float
    description: str
    grid_points: int
    nominal_operating_point: OperatingPoint
    failure_models: FailureModels
    response_grid: ResponseGrid
    simulation: SimulationParameters
    warnings: list[str]


class DailyAvailability(BaseModel):
    day: int
    mean_availability: float = Field(ge=0, le=1)
    p10_availability: float = Field(ge=0, le=1)
    p90_availability: float = Field(ge=0, le=1)
    expected_lost_tonnes: float = Field(ge=0)


class TwinFailureEvent(BaseModel):
    simulation_index: int
    failure_type: str
    start_day: int
    degradation_days: int
    repair_start_day: int
    repair_days: float
    observed_repair_days: float
    end_day: float
    severity: float
    min_availability: float
    lost_tonnes: float


class TwinSimulationResponse(BaseModel):
    model_version: str
    plant_name: str
    horizon_days: int
    n_simulations: int
    seed: int | None
    planned_daily_output_t: float
    expected_downtime_days: float
    p90_downtime_days: float
    expected_lost_tonnes: float
    p90_lost_tonnes: float
    probability_any_failure: float
    event_count: int
    events_returned: int
    events_truncated: bool
    initial_operating_point: OperatingPoint
    duration_seconds: float
    daily_availability: list[DailyAvailability]
    events: list[TwinFailureEvent]
    components: list[ComponentResult]
    warnings: list[str]
