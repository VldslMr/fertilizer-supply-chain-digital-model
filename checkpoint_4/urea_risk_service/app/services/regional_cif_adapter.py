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
    """Возвращает три прогноза только внутри подтвержденного периода модели."""
    return regional_cif(origin_port, destination_port, as_of.isoformat())
