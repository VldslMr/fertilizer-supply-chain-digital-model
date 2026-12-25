"""Маршруты регионального CIF и Netback."""

from __future__ import annotations

from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_current_user
from app.schemas.logistics import NetbackRequest, NetbackResponse, RegionalRoute, CurrentNetbackRequest, CurrentNetbackResponse, DatedNetbackRequest, DatedNetbackResponse
from app.integrations.regional_cif_rolling.dated_service import forecast_dated_netback, coverage
from app.integrations.regional_cif.current_service import forecast_current_netback
from app.services.regional_cif_adapter import calculate_netback, list_supported_routes

router = APIRouter(prefix="/logistics", tags=["Региональный CIF и Netback"])


@router.get("/routes", response_model=list[RegionalRoute])
def routes() -> list[dict]:
    """Возвращает 26 поддержанных пар стран и портов."""
    return list_supported_routes()


@router.post("/netback", response_model=NetbackResponse)
def netback(
    request: NetbackRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Рассчитывает региональный CIF или принимает внешний прогноз и вычитает доставку один раз."""
    try:
        return calculate_netback(request)
    except KeyError as exc:
        if exc.args and str(exc.args[0]).startswith("Unsupported country/port pair:"):
            raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
        raise
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/current-netback", response_model=CurrentNetbackResponse)
def current_netback(
    request: CurrentNetbackRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Актуальный снимок CIF/FOB и Netback, без ручной будущей задержки."""
    try:
        return forecast_current_netback(**request.model_dump())
    except KeyError as exc:
        if exc.args and str(exc.args[0]).startswith(("Unsupported country/port pair:", "Unsupported route:")):
            raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
        raise
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/cif-coverage", response_model=list[RegionalRoute])
def cif_coverage(as_of: date, horizon_days: int = Query(default=90, ge=1, le=90)):
    """Only port pairs with a CIF value for all months of the risk scenario."""
    return coverage(as_of, horizon_days)


@router.post("/dated-netback", response_model=DatedNetbackResponse)
def dated_netback(request: DatedNetbackRequest, user_id: str = Depends(get_current_user)) -> dict:
    """Actual historical CIF with marked estimates for gaps; latest forecast through March 2027."""
    try:
        return forecast_dated_netback(**request.model_dump())
    except KeyError as exc:
        if exc.args and str(exc.args[0]).startswith(("Unsupported country/port pair:", "Unsupported route:")):
            raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
        raise
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
