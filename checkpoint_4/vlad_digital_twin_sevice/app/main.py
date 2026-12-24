"""Точка входа самостоятельного API цифрового двойника."""

from fastapi import FastAPI

from app.api import auth, info, twin
from app.config import APP_VERSION
from app.schemas.info import RootResponse

app = FastAPI(
    title="Сервис суточного цифрового двойника карбамида",
    version=APP_VERSION,
    description="Физическая сетка, сценарии сбоев и ремонтов, доступность и потерянные тонны",
)

app.include_router(info.router)
app.include_router(auth.router)
app.include_router(twin.router)


@app.get("/", response_model=RootResponse)
def root() -> dict[str, str]:
    return {"message": "Сервис цифрового двойника работает", "docs": "/docs", "info": "/info"}
