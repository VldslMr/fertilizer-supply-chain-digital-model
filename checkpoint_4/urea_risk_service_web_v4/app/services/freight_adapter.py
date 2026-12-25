"""Сервисный адаптер маршрутного калькулятора морской доставки."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from app.integrations.logistics.freight import (
    bunker_price,
    fleet_needed,
    load_routes,
    load_vessel,
    tc_rate,
    voyage_cost,
)
from app.schemas.freight import FreightQuoteRequest
from app.services.price_adapter import brent_at

SERIES_PATH = Path(__file__).resolve().parents[1] / "integrations" / "logistics" / "data" / "processed" / "transport_cost_monthly.csv"
VESSELS_PATH = Path(__file__).resolve().parents[1] / "integrations" / "logistics" / "data" / "reference" / "vessel_classes.csv"


def latest_bdi(as_of: date) -> tuple[float, date]:
    frame = pd.read_csv(SERIES_PATH, parse_dates=["date"])
    available = frame[frame["date"] <= pd.Timestamp(as_of)]
    if available.empty:
        raise KeyError(f"Нет BDI на дату {as_of}")
    row = available.iloc[-1]
    return float(row["bdi_avg"]), row["date"].date()


def calculate_route_freight(
    origin: str,
    destination: str,
    scenario: str,
    vessel_class: str,
    bdi: float,
    brent: float,
    war_gulf_pct: float,
    war_red_sea_pct: float,
    extra_wait_days: float,
) -> dict:
    routes = load_routes()
    match = routes[
        routes["origin"].eq(origin)
        & routes["dest"].eq(destination)
        & routes["scenario"].eq(scenario)
    ]
    if match.empty:
        raise KeyError(f"Маршрут не найден: {origin} в {destination}, {scenario}")
    route = match.iloc[0]
    vessel = load_vessel(vessel_class)
    raw = voyage_cost(
        distance_nm=float(route["distance_nm"]),
        vessel=vessel,
        tc=tc_rate(bdi),
        bunker=bunker_price(brent),
        via_suez=bool(route["via_suez"]),
        war_gulf_pct=war_gulf_pct,
        war_red_sea_pct=war_red_sea_pct,
        extra_wait_days=extra_wait_days,
    )
    return {
        "origin": origin,
        "destination": destination,
        "scenario": scenario,
        "vessel_class": vessel_class,
        "distance_nm": float(route["distance_nm"]),
        "bdi": float(bdi),
        "brent_usd_per_bbl": float(brent),
        "total_usd_per_t": float(raw["total"]),
        "hire_usd_per_t": float(raw["hire"]),
        "fuel_usd_per_t": float(raw["fuel"]),
        "fees_usd_per_t": float(raw["fees"]),
        "war_usd_per_t": float(raw["war"]),
        "voyage_days": float(raw["T_days"]),
        "sea_days_one_way": float(route["distance_nm"]) / (float(vessel.speed_kn) * 24.0),
        "parcel_t": float(vessel.parcel_t),
        "speed_kn": float(vessel.speed_kn),
        "time_charter_usd_per_day": float(tc_rate(bdi)),
        "bunker_usd_per_t": float(bunker_price(brent)),
        "via_hormuz": bool(route["via_hormuz"]),
        "via_suez": bool(route["via_suez"]),
        "via_bab_el_mandeb": bool(route["via_bab_el_mandeb"]),
        "via_cape": bool(route["via_cape"]),
        "war_gulf_pct": float(war_gulf_pct),
        "war_red_sea_pct": float(war_red_sea_pct),
    }


def freight_reference() -> dict:
    routes = load_routes()
    routes["passages"] = routes["passages"].astype("object").where(routes["passages"].notna(), None)
    vessels = pd.read_csv(VESSELS_PATH)
    vessels["note"] = vessels["note"].astype("object").where(vessels["note"].notna(), None)
    return {
        "routes": routes.to_dict("records"),
        "vessels": vessels.to_dict("records"),
        "scenarios": sorted(routes["scenario"].unique().tolist()),
        "notes": [
            "Стоимость является сценарной оценкой, а не предложением перевозчика",
            "BDI задает ставку аренды, Brent задает цену топлива",
            "Военная страховка задается в процентах стоимости судна за рейс",
        ],
    }


def calculate_direct_freight(request: FreightQuoteRequest) -> dict:
    bdi_month = None
    brent_month = None
    if request.bdi is None:
        bdi, bdi_month = latest_bdi(request.as_of)
        brent = brent_at(request.as_of)
        brent_month = request.as_of
    else:
        bdi = request.bdi
        brent = request.brent
    quote = calculate_route_freight(
        origin=request.origin_port,
        destination=request.destination_port,
        scenario=request.route_scenario,
        vessel_class=request.vessel_class,
        bdi=bdi,
        brent=brent,
        war_gulf_pct=request.war_gulf_pct,
        war_red_sea_pct=request.war_red_sea_pct,
        extra_wait_days=request.extra_wait_days,
    )
    fleet = None
    if request.annual_volume_t is not None:
        fleet = fleet_needed(
            request.annual_volume_t,
            quote["voyage_days"],
            load_vessel(request.vessel_class),
        )
    return {
        **quote,
        "bdi_market_month": bdi_month,
        "brent_market_month": brent_month,
        "annual_volume_t": request.annual_volume_t,
        "fleet_vessels_required": fleet,
        "assumptions": [
            "Ставка аренды рассчитана по линейной зависимости от BDI",
            "Цена топлива рассчитана по коэффициенту от Brent",
            "Портовые сборы, скорость, расход топлива и стоимость судна взяты из справочников маршрутов и судов",
            "Длительность рейса включает путь в обе стороны, портовые операции и ожидание",
        ],
        "warnings": [
            "Результат является сценарной оценкой, а не фактической котировкой перевозчика",
            "Потребное число судов является непрерывной расчетной величиной без округления вверх",
        ],
    }
