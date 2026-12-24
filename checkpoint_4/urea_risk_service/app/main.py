"""Точка входа FastAPI."""

from fastapi import FastAPI

from app.api import auth, delivery, freight, history, info, logistics, market, risk, twin
from app.config import APP_VERSION
from app.schemas.info import RootResponse

app = FastAPI(
    title="Сервис оценки риска простоя карбамида",
    version=APP_VERSION,
    description="Суточный цифровой двойник, цены, энергия, логистика и потерянная маржа",
)

app.include_router(info.router)
app.include_router(auth.router)
app.include_router(market.router)
app.include_router(twin.router)
app.include_router(freight.router)
app.include_router(delivery.router)
app.include_router(logistics.router)
app.include_router(risk.router)
app.include_router(history.router)


@app.get("/", response_model=RootResponse)
def root() -> dict[str, str]:
    return {"message": "Сервис работает", "docs": "/docs", "info": "/info"}
