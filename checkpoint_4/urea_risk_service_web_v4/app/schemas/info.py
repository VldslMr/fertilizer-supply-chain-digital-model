"""Описание сервиса."""

from pydantic import BaseModel, ConfigDict, Field


class ModuleDescriptions(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    twin: str = Field(alias="Цифровой двойник")
    price: str = Field(alias="Ценовая модель")
    delivery: str = Field(alias="Морская доставка")
    logistics: str = Field(alias="Региональная логистика")


class InfoResponse(BaseModel):
    name: str
    version: str
    description: str
    main_scenario: str
    docs_url: str
    modules: ModuleDescriptions
    features: list[str]
    limitations: list[str]


class HealthResponse(BaseModel):
    status: str


class RootResponse(BaseModel):
    message: str
    docs: str
    info: str
