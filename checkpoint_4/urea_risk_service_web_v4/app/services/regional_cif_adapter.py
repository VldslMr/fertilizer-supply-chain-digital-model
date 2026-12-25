"""Подключение регионального CIF и Netback."""

from __future__ import annotations

from datetime import date

from app.integrations.regional_cif.netback_service import (
    forecast_netback,
    regional_cif,
    supported_routes,
)
from app.schemas.logistics import NetbackRequest


def list_supported_routes() -> list[dict]:
    return supported_routes()


def calculate_netback(request: NetbackRequest) -> dict:
    return forecast_netback(**request.model_dump())


def regional_cif_forecasts(origin_port: str, destination_port: str, as_of: date) -> list[dict]:
    """Исторические прогнозы или актуальный снимок CIF при наличии данных маршрута."""
    return regional_cif(origin_port, destination_port, as_of.isoformat())


def dated_cif_prices(origin_port: str, destination_port: str, as_of: date, horizon_days: int) -> list[dict]:
    from app.integrations.regional_cif_rolling.dated_service import risk_prices
    return risk_prices(origin_port, destination_port, as_of, horizon_days)
