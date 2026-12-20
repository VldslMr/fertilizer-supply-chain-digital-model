"""Схемы Pydantic v2 для эндпоинтов модуля Лизы (договорённость о полях запроса и ответа)."""
from datetime import date                             # даты: первое число месяца
from enum import Enum                                 # фиксированный список значений
from pydantic import BaseModel, Field                 # схемы и проверки полей


class Region(str, Enum):
    europe = "europe"            # газ TTF, ряд gas_europe
    usa = "usa"                  # газ Henry Hub, ряд gas_us
    asia_lng = "asia_lng"        # импортный СПГ Японии, ряд lng_japan
    russia = "russia"            # регулируемая цена Газпрома, хранится в справочнике
    middle_east = "middle_east"  # регулируемая цена метана Saudi Aramco, хранится в справочнике
    china = "china"              # угольный маршрут, ряд coal_aus


class PricePoint(BaseModel):     # ответ GET /market/prices, одна запись
    series: str                  # имя ряда, например "urea"
    month: date                  # первое число месяца
    value: float                 # цена в единицах ряда, см. SeriesInfo.unit


class SeriesInfo(BaseModel):     # ответ GET /market/series, одна запись
    name: str                    # "urea"
    unit: str                    # "$/mt" или "$/mmbtu" из Pink Sheet
    first_month: date
    last_month: date


class GasPrice(BaseModel):       # ответ GET /market/gas
    region: Region
    source: str                  # ряд Pink Sheet или описание регулируемой цены
    month: date
    usd_per_mmbtu: float = Field(gt=0)


class PriceForecast(BaseModel):  # ответ GET /price/forecast, одна запись на горизонт
    as_of: date                  # последний месяц известных цен
    target_month: date           # месяц, на который прогноз
    horizon: int = Field(ge=1, le=3)
    p10: float = Field(gt=0)     # долларов за тонну
    p50: float = Field(gt=0)
    p90: float = Field(gt=0)
    model_version: str           # "ridge_h1", "rf_h2", "rf_h3"
