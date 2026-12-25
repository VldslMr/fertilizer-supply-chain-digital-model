"""Отдельные маршруты суточного цифрового двойника цифрового двойника."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_user
from app.schemas.twin import TwinParametersResponse, TwinSimulationRequest, TwinSimulationResponse
from app.services.twin_adapter import run_direct_twin, twin_parameters

router = APIRouter(prefix="/twin", tags=["Цифровой двойник"])


@router.get("/parameters", response_model=TwinParametersResponse)
def parameters() -> dict:
    """Возвращает физическую сетку и синтетические параметры сбоев."""
    return twin_parameters()


@router.post("/simulate", response_model=TwinSimulationResponse)
def simulate(
    request: TwinSimulationRequest,
    user_id: str = Depends(get_current_user),
) -> dict:
    """Запускает двойник без рыночного и денежного расчета."""
    try:
        return run_direct_twin(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
