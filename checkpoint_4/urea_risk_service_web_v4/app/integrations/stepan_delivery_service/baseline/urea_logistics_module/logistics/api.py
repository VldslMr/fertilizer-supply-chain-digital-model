"""Optional FastAPI router; include it in the team's existing FastAPI app."""
import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException

from .calculator import (LogisticsError, calculate_delivery, list_ports, list_routes,
                         list_origins, list_destinations)
from .schemas import (DeliveryRequest, DeliveryResponse, ErrorResponse, PortRecord, RouteRecord,
                      OriginOption, DestinationOption)

router = APIRouter(prefix="/logistics", tags=["logistics"])


def _http_error(exc: LogisticsError) -> HTTPException:
    status = {
        "UNKNOWN_PORT": 404,
        "ROUTE_NOT_FOUND": 404,
        "SNAPSHOT_NOT_FOUND": 404,
        "DATA_UNAVAILABLE": 503,
        "INVALID_INPUT": 422,
        "UNSUPPORTED_CARGO": 422,
    }.get(exc.code, 500)
    return HTTPException(status_code=status, detail={"code": exc.code, "message": str(exc)})


@router.post(
    "/calculate",
    response_model=DeliveryResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Port, route or rate snapshot not found"},
        503: {"model": ErrorResponse, "description": "Source data unavailable"},
    },
)
def calculate(request: DeliveryRequest):
    try:
        return calculate_delivery(**request.model_dump())
    except LogisticsError as exc:
        raise _http_error(exc) from exc


@router.get("/ports", response_model=list[PortRecord], responses={503: {"model": ErrorResponse}})
def ports():
    try:
        return list_ports()
    except (sqlite3.Error, OSError) as exc:
        raise _http_error(LogisticsError("DATA_UNAVAILABLE", "Logistics database unavailable")) from exc


@router.get("/delivery-routes", response_model=list[RouteRecord], responses={503: {"model": ErrorResponse}})
def routes(
    origin_region_id: str | None = None,
    dest_region_id: str | None = None,
    scenario: Literal["normal", "no_red_sea"] | None = None,
):
    try:
        return list_routes(origin_region_id, dest_region_id, scenario)
    except LogisticsError as exc:
        raise _http_error(exc) from exc
    except (sqlite3.Error, OSError) as exc:
        raise _http_error(LogisticsError("DATA_UNAVAILABLE", "Logistics database unavailable")) from exc

@router.get("/origins", response_model=list[OriginOption],
            responses={503: {"model": ErrorResponse}})
def origins(scenario: Literal["normal", "no_red_sea"] | None = None):
    """Populate the departure dropdown only with supported departure ports."""
    try:
        return list_origins(scenario)
    except LogisticsError as exc:
        raise _http_error(exc) from exc


@router.get("/destinations", response_model=list[DestinationOption],
            responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}})
def destinations(origin_port_id: str,
                 scenario: Literal["normal", "no_red_sea"] | None = None):
    """Populate destination and available scenario options for the selected origin."""
    try:
        return list_destinations(origin_port_id, scenario)
    except LogisticsError as exc:
        raise _http_error(exc) from exc
