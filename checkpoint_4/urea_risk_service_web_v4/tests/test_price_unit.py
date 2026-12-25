"""Прямые проверки ценовой модели внутри общего проекта."""

import pytest

from app.integrations.price.price_service import (
    forecast_price,
    gas_price,
    get_prices,
    load_prices,
    make_table,
)
from app.schemas.market import GasPriceResponse, PriceForecastResponse

PRICES = load_prices()


def test_prices_loaded():
    assert PRICES.shape[1] == 20
    assert (PRICES.index.to_series().diff().dropna().dt.days.between(28, 31)).all()
    assert PRICES.loc["2011-02-01", "urea"] == 358.1


def test_get_prices_unknown_series():
    with pytest.raises(KeyError):
        get_prices(PRICES, ["no_such_series"])


def test_get_prices_period():
    rows = get_prices(PRICES, ["urea"], "2026-01-01", "2026-03-01")
    assert len(rows) == 3 and rows[0]["series"] == "urea"


def test_forecast_shape_and_order():
    result = forecast_price(PRICES)
    assert [row["horizon"] for row in result] == [1, 2, 3]
    for row in result:
        PriceForecastResponse(**row)
        assert row["p10"] <= row["p50"] <= row["p90"]


def test_forecast_reasonable():
    now = PRICES["urea"].iloc[-1]
    for row in forecast_price(PRICES):
        assert now / 2 < row["p50"] < now * 2


def test_forecast_uses_only_past():
    as_of = PRICES.index[-4]
    truncated = forecast_price(PRICES.loc[:as_of], as_of=as_of)
    complete = forecast_price(PRICES, as_of=as_of)
    assert truncated == complete


def test_forecast_bad_horizon():
    with pytest.raises(ValueError):
        forecast_price(PRICES, horizons=(4,))


def test_target_is_not_feature():
    assert "y" in make_table(PRICES, 1).columns
    assert "urea" not in make_table(PRICES, 1).columns


@pytest.mark.parametrize("region", ["europe", "usa", "asia_lng", "russia", "middle_east", "china"])
def test_gas_price_all_regions(region):
    GasPriceResponse(**gas_price(region, PRICES))


def test_gas_price_known_values():
    assert gas_price("europe", PRICES, "2026-09-01")["usd_per_mmbtu"] == round(PRICES.loc["2026-09-01", "gas_europe"], 3)
    assert gas_price("middle_east", PRICES, "2025-06-01")["usd_per_mmbtu"] == 2.15


def test_gas_price_unknown_region():
    with pytest.raises(KeyError):
        gas_price("mars", PRICES)
