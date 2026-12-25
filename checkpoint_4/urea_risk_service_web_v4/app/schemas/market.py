"""Рыночные структуры ответов."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class PricePoint(BaseModel):
    month: date
    series: str
    value: float


class GasPriceResponse(BaseModel):
    region: str
    source: str
    month: date
    usd_per_mmbtu: float = Field(gt=0)


class PriceForecastResponse(BaseModel):
    as_of: date
    target_month: date
    horizon: int = Field(ge=1, le=3)
    p10: float = Field(gt=0)
    p50: float = Field(gt=0)
    p90: float = Field(gt=0)
    model_version: str
