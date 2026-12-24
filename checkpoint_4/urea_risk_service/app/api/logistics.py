"""Маршруты регионального CIF и Netback."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.schemas.logistics import NetbackRequest, NetbackResponse, RegionalRoute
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
