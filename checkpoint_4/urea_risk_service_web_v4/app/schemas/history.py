"""Схемы истории запусков."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from app.schemas.risk import RiskResponse


class HistoryItem(BaseModel):
    id: int
    run_id: str
    status: str
    sale_basis: str
    region: str
    seed: int | None
    expected_loss_usd: float
    var95_usd: float
    cvar95_usd: float
    created_at: datetime


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int
    limit: int
    offset: int


class DeleteResponse(BaseModel):
    deleted: bool
    run_id: str


class StoredRiskResponse(RiskResponse):
    pass
