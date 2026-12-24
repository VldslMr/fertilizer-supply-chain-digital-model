"""Информационные маршруты самостоятельного сервиса."""

from fastapi import APIRouter

from app.config import APP_VERSION
from app.schemas.info import HealthResponse, InfoResponse
from app.services.twin_adapter import twin_parameters

router = APIRouter(tags=["Информация"])


@router.get("/info", response_model=InfoResponse)
def info() -> dict:
    parameters = twin_parameters()
    return {
        "name": "Сервис суточного цифрового двойника карбамида",
        "version": APP_VERSION,
        "model_version": parameters["model_version"],
        "description": "Физическая сетка, сценарии сбоев и ремонтов, суточная доступность и потерянные тонны",
        "main_scenario": "POST /twin/simulate",
        "docs_url": "/docs",
        "grid_points": parameters["grid_points"],
        "features": [
            "672 заранее рассчитанных физических режима",
            "Интерполяция по активности катализатора, давлению и тепловому потоку",
            "Сценарии деградации, дробного ремонта и частичной доступности",
            "Суточные распределения доступности и потерянных тонн",
            "События сбоев и вероятность хотя бы одного сбоя",
            "Наработка компонентов для планового обслуживания",
            "JWT с идентификатором пользователя и сроком действия",
        ],
        "limitations": [
            "Частоты сбоев и длительности ремонтов являются синтетическими",
            "Остаток наработки не является прогнозом времени до отказа",
            "Экономические потери, цены и доставка в этот модуль не входят",
            "Сохраненная физическая сетка используется вместо полного физического расчета при каждом запросе",
        ],
    }


@router.get("/health", response_model=HealthResponse)
def health() -> dict:
    parameters = twin_parameters()
    return {
        "status": "ok",
        "model_version": parameters["model_version"],
        "grid_points": parameters["grid_points"],
    }
