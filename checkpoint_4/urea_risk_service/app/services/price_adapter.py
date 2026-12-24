"""Подключение ценовой модели и справочника расхода энергии."""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import pandas as pd

from app.config import INTEGRATIONS
from app.integrations.price.price_service import (
    ARTIFACTS,
    DATA,
    forecast_price,
    gas_price,
    get_prices,
    load_prices,
    train_and_save,
)

K_PATH = DATA / "k_database_hhv.csv"
REGION_TO_PRICE_REGION = {
    "europe": "europe",
    "usa": "usa",
    "asia_lng": "asia_lng",
    "india": "asia_lng",
    "russia": "russia",
    "middle_east": "middle_east",
    "china": "china",
}


@lru_cache(maxsize=1)
def prices_frame() -> pd.DataFrame:
    return load_prices()


def ensure_price_artifacts() -> None:
    required = [ARTIFACTS / f"price_h{h}.joblib" for h in (1, 2, 3)]
    if not all(path.exists() for path in required):
        train_and_save(prices_frame(), ARTIFACTS)


def market_prices(series: list[str], date_from: str | None, date_to: str | None) -> list[dict]:
    return get_prices(prices_frame(), series, date_from, date_to)


def regional_gas(region: str, as_of: date) -> dict:
    mapped = REGION_TO_PRICE_REGION[region]
    result = gas_price(mapped, prices_frame(), pd.Timestamp(as_of))
    result["requested_region"] = region
    return result


def price_forecasts(as_of: date) -> list[dict]:
    ensure_price_artifacts()
    return forecast_price(prices_frame(), as_of=pd.Timestamp(as_of))


def energy_coefficient(region: str, technology: str) -> tuple[float, str]:
    table = pd.read_csv(K_PATH)
    expected_route = "coal" if region == "china" else "gas"
    match = table[
        table["Тип завода / Технология"].eq(technology)
        & table["Маршрут"].eq(expected_route)
    ]
    if match.empty:
        raise KeyError(f"Технология не найдена для региона: {technology}, {region}")
    row = match.iloc[0]
    return float(row["k_MMBtu_т_карбамида_HHV"]), str(row["Источник"])


def brent_at(as_of: date) -> float:
    frame = prices_frame()
    timestamp = pd.Timestamp(as_of)
    if timestamp not in frame.index:
        raise KeyError(f"Нет Brent на {as_of}")
    return float(frame.loc[timestamp, "brent"])


def latest_data_month() -> date:
    return prices_frame().index[-1].date()
