"""Схемы отдельного маршрутного калькулятора морской доставки."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FreightRoute(BaseModel):
    origin: str
    dest: str
    scenario: str
    distance_nm: float
    sea_days_one_way: float
    via_hormuz: bool
    via_suez: bool
    via_bab_el_mandeb: bool
    via_cape: bool
    passages: str | None


class VesselInfo(BaseModel):
    vessel_class: str
    dwt_low: float
    dwt_high: float
    dwt_typical: float
    parcel_t: float
    speed_kn: float
    fuel_laden_tpd: float
    fuel_ballast_tpd: float
    fuel_port_tpd: float
    draft_m: float
    source: str
    is_estimate: bool
    note: str | None


class FreightReferenceResponse(BaseModel):
    routes: list[FreightRoute]
    vessels: list[VesselInfo]
    scenarios: list[str]
    notes: list[str]


class FreightQuoteRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "origin_port": "Mesaieed (QA)",
                "destination_port": "Kandla (IN)",
                "as_of": "2026-09-01",
                "route_scenario": "normal",
                "vessel_class": "Supramax",
                "war_gulf_pct": 0.1,
                "annual_volume_t": 1000000.0,
            }
        },
    )

    origin_port: str = Field(min_length=1)
    destination_port: str = Field(min_length=1)
    as_of: date
    route_scenario: Literal["normal", "no_red_sea"] = "normal"
    vessel_class: Literal["Handysize", "Supramax", "Ultramax"] = "Supramax"
    bdi: float | None = Field(default=None, gt=0)
    brent: float | None = Field(default=None, gt=0)
    war_gulf_pct: float = Field(default=0.0, ge=0, le=100)
    war_red_sea_pct: float = Field(default=0.0, ge=0, le=100)
    extra_wait_days: float = Field(default=0.0, ge=0, le=90)
    annual_volume_t: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_market_pair(self) -> "FreightQuoteRequest":
        if (self.bdi is None) != (self.brent is None):
            raise ValueError("BDI и Brent нужно задавать вместе или не задавать оба")
        return self


class RouteFreightQuote(BaseModel):
    """Типизированная котировка, вложенная в общий расчет риска."""

    origin: str
    destination: str
    scenario: str
    vessel_class: str
    distance_nm: float
    bdi: float
    brent_usd_per_bbl: float
    total_usd_per_t: float
    hire_usd_per_t: float
    fuel_usd_per_t: float
    fees_usd_per_t: float
    war_usd_per_t: float
    voyage_days: float
    sea_days_one_way: float
    parcel_t: float
    speed_kn: float
    time_charter_usd_per_day: float
    bunker_usd_per_t: float
    via_hormuz: bool
    via_suez: bool
    via_bab_el_mandeb: bool
    via_cape: bool
    war_gulf_pct: float
    war_red_sea_pct: float


class FreightQuoteResponse(RouteFreightQuote):
    bdi_market_month: date | None
    brent_market_month: date | None
    annual_volume_t: float | None
    fleet_vessels_required: float | None
    assumptions: list[str]
    warnings: list[str]
