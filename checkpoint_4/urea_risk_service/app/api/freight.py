"""Маршруты совместимого сценарного расчета фрахта."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.schemas.freight import FreightQuoteRequest, FreightQuoteResponse, FreightReferenceResponse
from app.services.freight_adapter import calculate_direct_freight, freight_reference

router = APIRouter(prefix="/freight", tags=["Сценарный фрахт для исторического расчета"])


@router.get("/reference", response_model=FreightReferenceResponse)
def reference() -> dict:
    """Возвращает маршруты, сценарии и классы судов."""
    return freight_reference()


@router.post("/quote", response_model=FreightQuoteResponse)
def quote(
    request: FreightQuoteRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Рассчитывает стоимость рейса и потребное число судов."""
    try:
        return calculate_direct_freight(request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
