"""Проверки модуля Лизы. Запуск из папки модуля: python -m pytest tests -q
Перед запуском должна быть папка artifacts (python price_service.py её создаёт)."""
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parents[1]))        # чтобы импортировать price_service из папки модуля

import pandas as pd
import pytest
from price_service import load_prices, get_prices, gas_price, forecast_price, make_table
from schemas import PriceForecast, GasPrice

PRICES = load_prices()                                 # цены загружаем один раз на все проверки


def test_prices_loaded():
    # 20 рядов, месяцы идут подряд без пропусков, исправление 2011 года на месте
    assert PRICES.shape[1] == 20
    assert (PRICES.index.to_series().diff().dropna().dt.days.between(28, 31)).all()
    assert PRICES.loc["2011-02-01", "urea"] == 358.1


def test_get_prices_unknown_series():
    # неизвестный ряд даёт ошибку (на сервере 404)
    with pytest.raises(KeyError):
        get_prices(PRICES, ["no_such_series"])


def test_get_prices_period():
    # фильтр по датам возвращает ровно нужные месяцы
    rows = get_prices(PRICES, ["urea"], "2026-01-01", "2026-03-01")
    assert len(rows) == 3 and rows[0]["series"] == "urea"


def test_forecast_shape_and_order():
    # три горизонта, месяцы прогноза идут подряд, P10 не больше P50, P50 не больше P90, ответ проходит схему
    result = forecast_price(PRICES)
    assert [r["horizon"] for r in result] == [1, 2, 3]
    for r in result:
        PriceForecast(**r)
        assert r["p10"] <= r["p50"] <= r["p90"]


def test_forecast_reasonable():
    # прогноз в разумных пределах: от половины до двух текущих цен
    now = PRICES["urea"].iloc[-1]
    for r in forecast_price(PRICES):
        assert now / 2 < r["p50"] < now * 2


def test_forecast_uses_only_past():
    # прогноз от прошлого месяца не меняется, если дописать будущие цены (нет подглядывания в будущее)
    as_of = PRICES.index[-4]
    a = forecast_price(PRICES.loc[:as_of], as_of=as_of)
    b = forecast_price(PRICES, as_of=as_of)
    assert a == b


def test_forecast_bad_horizon():
    # горизонт 4 не поддерживается (на сервере 422)
    with pytest.raises(ValueError):
        forecast_price(PRICES, horizons=(4,))


def test_target_is_not_feature():
    # ответ y не попадает в признаки
    assert "y" in make_table(PRICES, 1).columns
    assert "urea" not in make_table(PRICES, 1).columns


@pytest.mark.parametrize("region", ["europe", "usa", "asia_lng", "russia", "middle_east", "china"])
def test_gas_price_all_regions(region):
    # для каждого региона есть положительная цена и ответ проходит схему
    GasPrice(**gas_price(region, PRICES))


def test_gas_price_known_values():
    # контрольные значения: Европа берётся из ряда, Саудовская Аравия из справочника
    assert gas_price("europe", PRICES, "2026-09-01")["usd_per_mmbtu"] == round(PRICES.loc["2026-09-01", "gas_europe"], 3)
    assert gas_price("middle_east", PRICES, "2025-06-01")["usd_per_mmbtu"] == 2.15


def test_gas_price_unknown_region():
    with pytest.raises(KeyError):
        gas_price("mars", PRICES)
