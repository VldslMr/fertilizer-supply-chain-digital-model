"""Схемы маршрутов, регионального CIF и Netback."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt


class RegionalRoute(BaseModel):
    origin_country: str
    dest_country: str
    origin: str
    dest: str
    distance_nm: int
    via_hormuz: bool
    via_suez: bool
    via_bab_el_mandeb: bool


class ExternalPriceRow(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    as_of: str
    target_month: str
    horizon: StrictInt = Field(ge=1, le=3)
    p10: float = Field(ge=0, strict=True)
    p50: float = Field(ge=0, strict=True)
    p90: float = Field(ge=0, strict=True)


class NetbackRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "example": {
                "origin": "Saudi Arabia",
                "destination": "India",
                "as_of": "2023-09",
                "war_gulf_pct": 0.1,
                "cargo_insurance_usd_t": 1.0,
                "inland_cost_usd_t": 10.0,
                "production_variable_cost_usd_t": 100.0,
            }
        },
    )

    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    as_of: str = Field(min_length=7)
    external_prices: list[ExternalPriceRow] | None = None
    price_basis: Literal["CIF", "FOB"] | None = None
    price_source: str | None = None
    scenario: Literal["normal", "no_red_sea"] = "normal"
    bdi: float | None = Field(default=None, gt=0, strict=True)
    brent_usd_bbl: float | None = Field(default=None, gt=0, strict=True)
    war_gulf_pct: float | None = Field(default=None, ge=0, strict=True)
    war_red_sea_pct: float | None = Field(default=None, ge=0, strict=True)
    extra_wait_days: float = Field(default=0, ge=0, strict=True)
    hormuz_closed: StrictBool = False
    cargo_insurance_usd_t: float | None = Field(default=None, ge=0, strict=True)
    inland_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)
    production_variable_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)


class MarketSnapshot(BaseModel):
    market_month: date | None
    bdi: float
    brent_usd_bbl: float
    stale_months: int | None
    source: str


class FreightAssumptions(BaseModel):
    bdi: float
    brent_usd_bbl: float
    war_gulf_pct: float | None
    war_red_sea_pct: float | None
    extra_wait_days: float
    hormuz_closed: bool
    cargo_insurance_usd_t: float | None


class FreightQuote(BaseModel):
    origin: str
    dest: str
    scenario: str
    distance_nm: int
    via_hormuz: bool
    via_suez: bool
    via_bab_el_mandeb: bool
    via_cape: bool
    status: str
    parcel_t: float | None = None
    sea_days_one_way: float | None = None
    round_trip_days: float | None = None
    extra_wait_days: float | None = None
    hire_usd_t: float | None = None
    fuel_usd_t: float | None = None
    fees_usd_t: float | None = None
    hull_war_risk_usd_t: float | None = None
    freight_usd_t: float | None = None
    cargo_insurance_usd_t: float | None = None
    delivery_usd_t: float | None = None
    warnings: list[str]
    assumptions: FreightAssumptions | None = None


class ScenarioValues(BaseModel):
    p10: float
    p50: float
    p90: float


class NetbackForecast(BaseModel):
    as_of: date
    target_month: date
    horizon: int
    p10: float
    p50: float
    p90: float
    point_cif: float | None = None
    model: str | None = None
    last_cif_month: date | None = None
    calibration_months: int | None = None
    latest_calibration_target: date | None = None
    price_basis: str
    status: str
    applied_delivery_usd_t: float | None
    marine_netback: ScenarioValues | None
    plant_netback: ScenarioValues | None
    plant_margin: ScenarioValues | None
    point_marine_netback: float | None
    point_plant_netback: float | None
    point_plant_margin: float | None


class NetbackResponse(BaseModel):
    as_of: date
    route: RegionalRoute
    scenario: str
    unit: str
    price_source: str
    interval_method: str
    market: MarketSnapshot
    quote: FreightQuote
    inland_cost_usd_t: float | None
    production_variable_cost_usd_t: float | None
    warnings: list[str]
    forecasts: list[NetbackForecast]


class CurrentNetbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    request_month: str | None = None
    scenario: Literal["normal", "no_red_sea"] = "normal"
    hormuz_closed: StrictBool = False
    inland_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)
    production_variable_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)


class CurrentMarketSnapshot(MarketSnapshot):
    bdi_month: date
    brent_month: date


class CurrentFreightQuote(FreightQuote):
    delay_policy: str
    baseline_port_wait_days: float
    delivery_days_estimated: float | None = None


class CurrentNetbackForecast(NetbackForecast):
    spread_multiplier: float | None = None
    lisa_fob_p10: float | None = None
    lisa_fob_p50: float | None = None
    lisa_fob_p90: float | None = None
    fob_model: str
    observation_horizon: int


class PortwatchTraffic(BaseModel):
    month: date | None
    daily_dry_bulk_mean: float | None
    coverage: float | None = None


class CurrentNetbackResponse(NetbackResponse):
    request_month: date
    effective_observation_month: date
    forecast_mode: Literal["regional_cif_from_lisa", "global_fob_proxy"]
    market: CurrentMarketSnapshot
    quote: CurrentFreightQuote
    forecasts: list[CurrentNetbackForecast]
    traffic: dict[str, PortwatchTraffic]


class DatedNetbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    origin: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    start_month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}(-01)?$")
    scenario: Literal["normal", "no_red_sea"] = "normal"
    hormuz_closed: StrictBool = False
    inland_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)
    production_variable_cost_usd_t: float | None = Field(default=None, ge=0, strict=True)


class DatedNetbackForecast(NetbackForecast):
    p10: float | None = None
    p50: float | None = None
    p90: float | None = None
    source_kind: Literal["actual", "historical_estimate", "forecast", "fob_proxy", "unavailable"]
    source_month: date | None = None
    tonnes: float | None = None
    observation_horizon: int | None = None
    spread_multiplier: float | None = None
    fob_model: str | None = None


class DatedNetbackResponse(NetbackResponse):
    start_month: date
    effective_observation_month: date
    forecast_end: date
    market: CurrentMarketSnapshot
    quote: CurrentFreightQuote
    forecasts: list[DatedNetbackForecast]
    traffic: dict[str, PortwatchTraffic]
