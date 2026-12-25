"""Таблицы сохраненных расчетов."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RiskRun(Base):
    __tablename__ = "risk_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(String(36), unique=True, index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), index=True, nullable=False, default="completed")
    sale_basis: Mapped[str] = mapped_column(String(10), index=True, nullable=False)
    region: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    seed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expected_loss: Mapped[float] = mapped_column(Float, nullable=False)
    var95: Mapped[float] = mapped_column(Float, nullable=False)
    cvar95: Mapped[float] = mapped_column(Float, nullable=False)
    request_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    response_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )
