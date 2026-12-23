"""Optional Pydantic v2 schemas used by the API adapter."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .database import DEFAULT_SNAPSHOT


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    origin_port_id: str = Field(min_length=1, examples=["QAMES"])
    dest_port_id: str = Field(min_length=1, examples=["BRPNG"])
    cargo_t: float = Field(gt=0, strict=True, examples=[40000])
    scenario: Literal["normal", "no_red_sea"] = "normal"
    departure_date: date | None = Field(default=None, description="Informational; does not refresh prices.")
    extra_cost_usd: float = Field(default=0, ge=0, strict=True)
    snapshot_id: str = Field(default=DEFAULT_SNAPSHOT, min_length=1)


class TimeBreakdown(BaseModel):
    pure_sea_days: float
    sea_with_weather_days: float
    loading_days: float
    unloading_days: float
    waiting_days: float
    passage_days: float
    ballast_days: float


class CostBreakdown(BaseModel):
    hire: float
    vlsfo: float
    mgo: float
    port_dues: float
    canals: float
    other_and_extra: float
    margin_reserve: float
    freight: float
    cargo_handling: float


class PricingInfo(BaseModel):
    snapshot_id: str
    pricing_mode: str
    description: str
    requested_departure_date: date | None
    hire_period_start: date
    hire_period_end: date
    bunker_hub: str
    fuel_price_date: date
    hire_usd_day: float
    vlsfo_usd_t: float
    mgo_usd_t: float
    currency: Literal["USD"]


class MarketBenchmark(BaseModel):
    load_market: str
    dest_market: str
    parcel_t: float
    low_usd_t: float
    high_usd_t: float
    quote_date: date
    source: str
    scope: str
    similar_parcel: bool
    standard_scenario: bool


class DeliveryResponse(BaseModel):
    route_id: str
    origin_port_id: str
    dest_port_id: str
    origin_port_name: str
    dest_port_name: str
    origin_region_id: str
    dest_region_id: str
    scenario: Literal["normal", "no_red_sea"]
    distance_nm: float
    distance_km: float
    passages: list[str]
    trade_evidence: Literal["priority", "variant", "candidate"]
    port_status: str
    cargo_t: float
    vessel_class: str
    vessel_payload_t: float
    delivery_days: float
    charter_days: float
    total_cost_usd: float
    cost_usd_per_t: float
    freight_usd_per_t: float
    low_cost_usd_per_t: float
    high_cost_usd_per_t: float
    time_breakdown: TimeBreakdown
    cost_breakdown_usd: CostBreakdown
    pricing: PricingInfo
    sources: dict[str, str]
    benchmark: MarketBenchmark | None
    warnings: list[str]


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    detail: ErrorDetail


class PortRecord(BaseModel):
    port_id: str
    port_name: str
    region_id: str
    region_name: str
    bunker_hub: str
    comtrade_country_code: str


class RouteRecord(BaseModel):
    route_id: str
    origin_port_id: str
    dest_port_id: str
    origin_port_name: str
    dest_port_name: str
    origin_region_id: str
    dest_region_id: str
    origin_comtrade_country_code: str
    dest_comtrade_country_code: str
    scenario: Literal["normal", "no_red_sea"]
    distance_nm: float
    distance_km: float
    suez_01: int
    straits_01: int
    evidence: Literal["priority", "variant", "candidate"]
    port_status: str
    rank: int | None
    passages: str
    distance_source: str
    bunker_hub: str


class OriginOption(BaseModel):
    port_id: str
    port_name: str
    region_id: str
    region_name: str
    comtrade_country_code: str
    destination_count: int


class RouteOption(BaseModel):
    route_id: str
    scenario: Literal["normal", "no_red_sea"]
    distance_nm: float
    distance_km: float
    evidence: Literal["priority", "variant", "candidate"]
    port_status: str


class DestinationOption(BaseModel):
    port_id: str
    port_name: str
    region_id: str
    region_name: str
    comtrade_country_code: str
    scenarios: list[Literal["normal", "no_red_sea"]]
    route_options: list[RouteOption]
