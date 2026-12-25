"""Входные и выходные схемы сквозного расчета риска."""

from __future__ import annotations

from datetime import date
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.freight import RouteFreightQuote
from app.schemas.market import PriceForecastResponse


class Region(str, Enum):
    europe = "europe"
    usa = "usa"
    asia_lng = "asia_lng"
    russia = "russia"
    middle_east = "middle_east"
    china = "china"
    india = "india"


class SaleBasis(str, Enum):
    fob = "fob"
    cif = "cif"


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


class SaleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    basis: SaleBasis = SaleBasis.fob
    origin_port: str = "Mesaieed (QA)"
    destination_port: str = "Kandla (IN)"
    route_scenario: str = "normal"
    vessel_class: str = "Supramax"
    cif_price_usd_per_t: float | None = Field(
        default=None,
        gt=0,
        description="Ручная сценарная CIF. Без нее используется фактический CIF, маркированная оценка исторического пропуска или актуальный прогноз. В клиентском UI ручного поля нет; параметр сохранен для совместимости API.",
    )
    war_gulf_pct: float = Field(default=0.0, ge=0, le=100)
    war_red_sea_pct: float = Field(default=0.0, ge=0, le=100)
    extra_wait_days: float = Field(default=0.0, ge=0, le=90)


class SimulationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: date
    horizon_days: int = Field(default=90, ge=1, le=90)
    n_simulations: int = Field(default=1000, ge=1, le=10_000)
    seed: int | None = Field(default=20261214, ge=0)
    bdi: float | None = Field(default=None, gt=0)
    brent: float | None = Field(default=None, gt=0)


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


class RiskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plant: PlantInput
    sale: SaleInput = Field(default_factory=SaleInput)
    simulation: SimulationInput
    components: list[ComponentInput] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_repair_and_technology(self) -> "RiskRequest":
        allowed = {"catalyst_aging", "heat_loss", "pressure_drop"}
        unknown = set(self.plant.repair_days) - allowed
        if unknown:
            raise ValueError(f"Неизвестные типы сбоев: {sorted(unknown)}")
        if any(value <= 0 or value > 120 for value in self.plant.repair_days.values()):
            raise ValueError("Ремонт должен длиться больше нуля и не больше 120 суток")
        if self.plant.region == Region.china and "уголь" not in self.plant.technology.lower():
            raise ValueError("Для Китая выберите угольную технологию из справочника")
        return self


class MetricSummary(BaseModel):
    price_case: str
    expected_loss_usd: float
    var95_usd: float
    cvar95_usd: float
    additional_hedge_usd: float


class MonthlyMargin(BaseModel):
    month: date
    forecast_horizon: int
    sale_price_usd_per_t: float
    energy_cost_usd_per_t: float
    freight_usd_per_t: float
    margin_usd_per_t: float


class ComponentResult(BaseModel):
    component_id: str
    expected_operating_hours_at_end: float
    expected_remaining_hours: float
    probability_service_interval_within_horizon: float
    probability_service_warning_within_horizon: float
    interpretation: str


class TradeRecord(BaseModel):
    month: date
    tonnes: float
    estimated: bool | None
    aggregation: str


class RouteCifRecord(BaseModel):
    month: date
    cif_usd_per_t: float
    tonnes: float
    aggregation: str


class TradeContext(BaseModel):
    source: str
    coverage_end: date
    origin_country: str | None
    origin_latest_export: TradeRecord | None
    destination_country: str | None
    destination_latest_import: TradeRecord | None
    limitation: str
    route_cif_observation_count: int | None = None
    route_valid_cif_count: int | None = None
    route_latest_cif: RouteCifRecord | None = None
    route_cif_coverage_start: date | None = None
    route_cif_coverage_end: date | None = None
    cif_model_as_of_start: date | None = None
    cif_model_as_of_end: date | None = None


class RegionalCifForecast(BaseModel):
    as_of: date
    target_month: date
    horizon: int = Field(ge=1, le=4)
    p10: float
    p50: float
    p90: float
    point_cif: float
    model: str
    last_cif_month: date
    calibration_months: int | None = None
    latest_calibration_target: date | None = None
    source_kind: str | None = None
    source_month: date | None = None
    tonnes: float | None = None
    observation_horizon: int | None = None


class RiskPriceForecast(PriceForecastResponse):
    horizon: int = Field(ge=1, le=4)


class ModelVersions(BaseModel):
    twin: str
    price: str
    regional_cif: str
    service: str


class RiskResponse(BaseModel):
    run_id: str
    created_at: str
    status: str
    plant_name: str
    sale_basis: SaleBasis
    start_date: date
    end_date: date
    horizon_days: int
    n_simulations: int
    seed: int | None
    expected_downtime_days: float
    expected_lost_tonnes: float
    probability_any_failure: float
    planned_daily_output_t: float
    energy_coefficient_mmbtu_per_t: float
    gas_price_usd_per_mmbtu: float
    freight: RouteFreightQuote | None
    monthly_margins: list[MonthlyMargin]
    base_result: MetricSummary
    price_sensitivity: list[MetricSummary]
    components: list[ComponentResult]
    trade_context: TradeContext
    forecasts: list[RiskPriceForecast]
    model_versions: ModelVersions
    assumptions: list[str]
    warnings: list[str]
    sale_price_source: str = "not_recorded"
    regional_cif_forecasts: list[RegionalCifForecast] | None = None


class ErrorResponse(BaseModel):
    detail: str
