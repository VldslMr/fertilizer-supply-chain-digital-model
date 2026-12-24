"""Схемы информационных ответов сервиса."""

from pydantic import BaseModel


class InfoResponse(BaseModel):
    name: str
    version: str
    model_version: str
    description: str
    main_scenario: str
    docs_url: str
    grid_points: int
    features: list[str]
    limitations: list[str]


class HealthResponse(BaseModel):
    status: str
    model_version: str
    grid_points: int


class RootResponse(BaseModel):
    message: str
    docs: str
    info: str
