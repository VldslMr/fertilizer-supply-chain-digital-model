"""Основной сценарий проекта."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.models import RiskRun
from app.db.session import get_db
from app.schemas.risk import RiskRequest, RiskResponse
from app.services.risk import calculate_risk

router = APIRouter(tags=["Расчет риска"])


@router.post("/forward", response_model=RiskResponse)
def forward(
    request: RiskRequest,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user),
) -> RiskResponse:
    run_id = str(uuid.uuid4())
    try:
        response = calculate_risk(request, run_id)
        record = RiskRun(
            public_id=run_id,
            user_id=user_id,
            status="completed",
            sale_basis=request.sale.basis.value,
            region=request.plant.region.value,
            seed=request.simulation.seed,
            expected_loss=response.base_result.expected_loss_usd,
            var95=response.base_result.var95_usd,
            cvar95=response.base_result.cvar95_usd,
            request_json=request.model_dump(mode="json"),
            response_json=response.model_dump(mode="json"),
        )
        db.add(record)
        db.commit()
        return response
    except KeyError as exc:
        db.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        raise
