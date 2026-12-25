"""Торговый контекст из данных региональной логистики."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA_PATH = Path(__file__).resolve().parents[1] / "integrations" / "trade" / "data" / "comtrade_urea_monthly.csv"
ROUTE_CIF_PATH = (
    Path(__file__).resolve().parents[1]
    / "integrations"
    / "regional_cif"
    / "data"
    / "cif_download"
    / "route_cif_pretest.csv"
)
PORT_COUNTRIES = {
    "Mesaieed (QA)": "Qatar",
    "Jubail (SA)": "Saudi Arabia",
    "Sur (OM)": "Oman",
    "Kandla (IN)": "India",
}


@lru_cache(maxsize=1)
def trade_frame() -> pd.DataFrame:
    return pd.read_csv(DATA_PATH, parse_dates=["date"])


@lru_cache(maxsize=1)
def route_cif_frame() -> pd.DataFrame:
    historical = pd.read_csv(ROUTE_CIF_PATH, parse_dates=["date"])
    refreshed = pd.read_csv(ROUTE_CIF_PATH.parent.parent / "cif_refresh" / "route_cif_posttest.csv", parse_dates=["date"])
    return pd.concat([historical, refreshed], ignore_index=True)


def route_cif_context(origin_port: str, destination_port: str) -> dict:
    frame = route_cif_frame()
    rows = frame[
        frame["origin"].eq(origin_port)
        & frame["dest"].eq(destination_port)
    ].copy()
    valid = rows[
        rows["cif_usd_t"].gt(0)
        & rows["tonnes"].ge(100)
        & rows["cif_usd_t"].notna()
    ].sort_values("date")
    latest = None
    if not valid.empty:
        row = valid.iloc[-1]
        latest = {
            "month": row["date"].date().isoformat(),
            "cif_usd_per_t": round(float(row["cif_usd_t"]), 4),
            "tonnes": float(row["tonnes"]),
            "aggregation": "пара стран по импортной таможенной стоимости",
        }
    return {
        "route_cif_observation_count": int(len(rows)),
        "route_valid_cif_count": int(len(valid)),
        "route_latest_cif": latest,
        "route_cif_coverage_start": rows["date"].min().date().isoformat() if not rows.empty else None,
        "route_cif_coverage_end": rows["date"].max().date().isoformat() if not rows.empty else None,
        "cif_model_as_of_start": "2022-01-01",
        "cif_model_as_of_end": "2026-11-01",
    }


def latest_record(country: str | None, flow: str) -> dict | None:
    if country is None:
        return None
    frame = trade_frame()
    rows = frame[
        frame["country"].eq(country)
        & frame["flow"].eq(flow)
        & frame["tonnes"].notna()
    ]
    if rows.empty:
        return None
    row = rows.sort_values("date").iloc[-1]
    return {
        "month": row["date"].date().isoformat(),
        "tonnes": float(row["tonnes"]),
        "estimated": None if pd.isna(row["estimated"]) else bool(row["estimated"]),
        "aggregation": "страна и весь мир",
    }


def market_context(origin_port: str, destination_port: str) -> dict:
    origin = PORT_COUNTRIES.get(origin_port)
    destination = PORT_COUNTRIES.get(destination_port)
    return {
        "source": "UN Comtrade HS 310210, региональные маршруты и торговый контекст",
        "coverage_end": trade_frame()["date"].max().date().isoformat(),
        "origin_country": origin,
        "origin_latest_export": latest_record(origin, "X"),
        "destination_country": destination,
        "destination_latest_import": latest_record(destination, "M"),
        "limitation": "Страновые объемы являются справочными. Маршрутный CIF является средней таможенной стоимостью страны, а не котировкой завода. История CIF: доступные фактические наблюдения с апреля 2015; пропуски могут иметь маркированную модельную оценку. Прогноз на декабрь 2026 — март 2027, только для поддержанных пар.",
        **route_cif_context(origin_port, destination_port),
    }
