"""Схемы статистической и инженерной оценки доставки."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DeliveryEstimateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        json_schema_extra={
            "example": {
                "origin_port_id": "QAMES",
                "dest_port_id": "BRPNG",
                "cargo_t": 40000,
                "scenario": "normal",
                "estimate_month": "2026-12",
            }
        },
    )

    origin_port_id: str = Field(min_length=1, examples=["QAMES"])
    dest_port_id: str = Field(min_length=1, examples=["BRPNG"])
    cargo_t: float = Field(gt=0, strict=True, examples=[40000])
    scenario: Literal["normal", "no_red_sea"] = "normal"
    estimate_month: Literal["2026-12"] = "2026-12"


class DeliveryTimeBreakdown(BaseModel):
    pure_sea_days: float
    sea_with_weather_days: float
    loading_days: float
    unloading_days: float
    waiting_days: float
    passage_days: float
    ballast_days: float


class StatisticalEstimate(BaseModel):
    method: str
    coverage: str
    scope: str
    price_reference_month: str
    usd_per_t: float
    total_usd: float
    is_observed_port_quote: bool


class DeliveryCostBreakdown(BaseModel):
    hire: float
    vlsfo: float
    mgo: float
    port_dues: float
    canals: float
    other_and_extra: float
    margin_reserve: float
    freight: float
    cargo_handling: float


class PhysicalEstimate(BaseModel):
    total_cost_usd: float
    cost_usd_per_t: float
    freight_usd_per_t: float
    rate_snapshot: str
    price_period: str
    vessel_class: str
    cost_breakdown_usd: DeliveryCostBreakdown


class HistoricalArgusBenchmark(BaseModel):
    report_date: str
    market: str
    parcel_t: float
    low_usd_t: float
    high_usd_t: float
    source_url: str
    scope: str


class DeliveryEstimateResponse(BaseModel):
    route_id: str
    origin_port_id: str
    dest_port_id: str
    origin_port_name: str
    dest_port_name: str
    distance_nm: float
    cargo_t: float
    scenario: Literal["normal", "no_red_sea"]
    delivery_days: float
    time_breakdown: DeliveryTimeBreakdown
    estimated_cost_usd: float
    estimated_cost_usd_per_t: float
    cost_basis: str
    cost_reference_month: str
    statistical_estimate: StatisticalEstimate | None
    physical_estimate: PhysicalEstimate
    historical_argus_benchmark: HistoricalArgusBenchmark | None
    warnings: list[str]
