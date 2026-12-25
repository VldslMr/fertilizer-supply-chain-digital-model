"""Калькулятор сроков и стоимости морской доставки."""

from __future__ import annotations

import sqlite3
from typing import Literal, NoReturn

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.integrations.stepan_delivery_service.baseline.urea_logistics_module.logistics.calculator import (
    LogisticsError,
)
from app.integrations.stepan_delivery_service.baseline.urea_logistics_module.logistics.schemas import (
    DeliveryRequest,
    DeliveryResponse,
    DestinationOption,
    ErrorResponse,
    OriginOption,
    PortRecord,
    RouteRecord,
)
from app.schemas.delivery import DeliveryEstimateRequest, DeliveryEstimateResponse
from app.services import delivery_adapter

router = APIRouter(prefix="/logistics", tags=["Морская доставка"])


def _raise_domain_error(exc: LogisticsError) -> NoReturn:
    status = {
        "UNKNOWN_PORT": 404,
        "ROUTE_NOT_FOUND": 404,
        "SNAPSHOT_NOT_FOUND": 404,
        "DATA_UNAVAILABLE": 503,
        "INVALID_INPUT": 422,
        "UNSUPPORTED_CARGO": 422,
    }.get(exc.code, 500)
    raise HTTPException(
        status_code=status,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


def _raise_data_error(exc: sqlite3.Error | OSError) -> NoReturn:
    raise HTTPException(
        status_code=503,
        detail={"code": "DATA_UNAVAILABLE", "message": "База логистики недоступна"},
    ) from exc


@router.get("/ports", response_model=list[PortRecord])
def ports() -> list[dict]:
    """Возвращает справочник портов и их идентификаторов."""
    try:
        return delivery_adapter.delivery_ports()
    except (sqlite3.Error, OSError) as exc:
        _raise_data_error(exc)


@router.get("/delivery-routes", response_model=list[RouteRecord])
def routes(
    origin_region_id: str | None = None,
    dest_region_id: str | None = None,
    scenario: Literal["normal", "no_red_sea"] | None = None,
) -> list[dict]:
    """Возвращает 66 направленных сценарных маршрутов с фильтрами."""
    try:
        return delivery_adapter.delivery_routes(origin_region_id, dest_region_id, scenario)
    except LogisticsError as exc:
        _raise_domain_error(exc)
    except (sqlite3.Error, OSError) as exc:
        _raise_data_error(exc)


@router.get("/origins", response_model=list[OriginOption])
def origins(
    scenario: Literal["normal", "no_red_sea"] | None = None,
) -> list[dict]:
    """Возвращает только порты с поддержанными отправлениями."""
    try:
        return delivery_adapter.delivery_origins(scenario)
    except LogisticsError as exc:
        _raise_domain_error(exc)
    except (sqlite3.Error, OSError) as exc:
        _raise_data_error(exc)


@router.get(
    "/destinations",
    response_model=list[DestinationOption],
    responses={404: {"model": ErrorResponse}},
)
def destinations(
    origin_port_id: str,
    scenario: Literal["normal", "no_red_sea"] | None = None,
) -> list[dict]:
    """Возвращает допустимые назначения для выбранного порта."""
    try:
        return delivery_adapter.delivery_destinations(origin_port_id, scenario)
    except LogisticsError as exc:
        _raise_domain_error(exc)
    except (sqlite3.Error, OSError) as exc:
        _raise_data_error(exc)


@router.post("/estimate-ml", response_model=DeliveryEstimateResponse)
def estimate_ml(
    request: DeliveryEstimateRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Возвращает основную оценку и отдельную инженерную альтернативу."""
    try:
        return delivery_adapter.estimate(request)
    except LogisticsError as exc:
        _raise_domain_error(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_ESTIMATE", "message": str(exc)},
        ) from exc


@router.post(
    "/calculate",
    response_model=DeliveryResponse,
    responses={
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
def calculate(
    request: DeliveryRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Выполняет отдельный инженерный расчет рейса."""
    try:
        return delivery_adapter.calculate(request)
    except LogisticsError as exc:
        _raise_domain_error(exc)
