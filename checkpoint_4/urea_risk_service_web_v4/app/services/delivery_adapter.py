"""Адаптер полного расчета доставки без изменения исходного модуля."""

from __future__ import annotations

from typing import Any

from app.integrations.stepan_delivery_service.baseline.urea_logistics_module.logistics.calculator import (
    calculate_delivery,
    list_destinations,
    list_origins,
    list_ports,
    list_routes,
)
from app.integrations.stepan_delivery_service.baseline.urea_logistics_module.logistics.schemas import (
    DeliveryRequest,
)
from app.integrations.stepan_delivery_service.delivery_service import estimate_delivery
from app.schemas.delivery import DeliveryEstimateRequest


def delivery_ports() -> list[dict[str, Any]]:
    return list_ports()


def delivery_routes(
    origin_region_id: str | None = None,
    dest_region_id: str | None = None,
    scenario: str | None = None,
) -> list[dict[str, Any]]:
    return list_routes(origin_region_id, dest_region_id, scenario)


def delivery_origins(scenario: str | None = None) -> list[dict[str, Any]]:
    return list_origins(scenario)


def delivery_destinations(
    origin_port_id: str,
    scenario: str | None = None,
) -> list[dict[str, Any]]:
    return list_destinations(origin_port_id, scenario)


def estimate(request: DeliveryEstimateRequest) -> dict[str, Any]:
    return estimate_delivery(**request.model_dump())


def calculate(request: DeliveryRequest) -> dict[str, Any]:
    return calculate_delivery(**request.model_dump())
