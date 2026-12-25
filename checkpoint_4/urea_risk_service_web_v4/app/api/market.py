"""Рыночные данные и прогнозы."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Query

from app.schemas.market import GasPriceResponse, PriceForecastResponse, PricePoint
from app.services.price_adapter import (
    latest_data_month,
    market_prices,
    price_forecasts,
    regional_gas,
)

router = APIRouter(prefix="/market", tags=["Рынок"])


@router.get("/prices", response_model=list[PricePoint])
def prices(
    series: list[str] = Query(default=["urea"]),
    date_from: str | None = None,
    date_to: str | None = None,
):
    try:
        return market_prices(series, date_from, date_to)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/gas", response_model=GasPriceResponse)
def gas(region: str, as_of: date | None = None):
    try:
        return regional_gas(region, as_of or latest_data_month())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/forecast", response_model=list[PriceForecastResponse])
def forecast(as_of: date | None = None):
    try:
        return price_forecasts(as_of or latest_data_month())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
