"""Чтение и защищенное удаление истории."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_admin_user, get_current_user
from app.db.models import RiskRun
from app.db.session import get_db
from app.schemas.history import DeleteResponse, HistoryItem, HistoryPage
from app.schemas.risk import RiskResponse

router = APIRouter(prefix="/history", tags=["История"])


@router.get("", response_model=HistoryPage)
def history(
    limit: int = Query(default=20, gt=0, le=100),
    offset: int = Query(default=0, ge=0),
    status: str | None = None,
    sale_basis: str | None = None,
    region: str | None = None,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user),
) -> dict:
    filters = [RiskRun.user_id == user_id]
    if status is not None:
        filters.append(RiskRun.status == status)
    if sale_basis is not None:
        filters.append(RiskRun.sale_basis == sale_basis)
    if region is not None:
        filters.append(RiskRun.region == region)
    total = db.scalar(select(func.count(RiskRun.id)).where(*filters)) or 0
    records = db.scalars(
        select(RiskRun)
        .where(*filters)
        .order_by(RiskRun.id.asc())
        .limit(limit)
        .offset(offset)
    ).all()
    items = [
        HistoryItem(
            id=record.id,
            run_id=record.public_id,
            status=record.status,
            sale_basis=record.sale_basis,
            region=record.region,
            seed=record.seed,
            expected_loss_usd=record.expected_loss,
            var95_usd=record.var95,
            cvar95_usd=record.cvar95,
            created_at=record.created_at,
        )
        for record in records
    ]
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{run_id}", response_model=RiskResponse)
def history_detail(
    run_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_current_user),
) -> RiskResponse:
    record = db.scalar(
        select(RiskRun).where(RiskRun.public_id == run_id, RiskRun.user_id == user_id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Запуск не найден")
    return RiskResponse.model_validate(record.response_json)


@router.delete("/{run_id}", response_model=DeleteResponse)
def delete_history(
    run_id: str,
    db: Session = Depends(get_db),
    user_id: str = Depends(get_admin_user),
) -> dict:
    record = db.scalar(
        select(RiskRun).where(RiskRun.public_id == run_id, RiskRun.user_id == user_id)
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Запуск не найден")
    db.delete(record)
    db.commit()
    return {"deleted": True, "run_id": run_id}
