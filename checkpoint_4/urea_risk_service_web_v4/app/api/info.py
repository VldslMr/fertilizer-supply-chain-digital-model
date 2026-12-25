"""Информационные маршруты."""

from fastapi import APIRouter

from app.config import APP_VERSION
from app.schemas.info import HealthResponse, InfoResponse

router = APIRouter(tags=["Информация"])


@router.get("/info", response_model=InfoResponse)
def info() -> dict:
    return {
        "name": "Сервис оценки риска простоя карбамида",
        "version": APP_VERSION,
        "description": "Совместный расчет суточной доступности, цены, энергии, фрахта и потерянной маржи",
        "main_scenario": "POST /forward с режимами FOB и CIF",
        "docs_url": "/docs",
        "modules": {
            "Цифровой двойник": "Суточная доступность, сбои, ремонт и потерянные тонны",
            "Ценовая модель": "Цены Pink Sheet, цена энергии по регионам и прогноз P10, P50, P90",
            "Морская доставка": "27 портов, 66 сценарных маршрутов, сроки и стоимость доставки, статистическая и инженерная оценки",
            "Региональная логистика": "26 маршрутов, региональный CIF, Netback, страховка и сценарии проливов",
        },
        "features": [
            "SQLAlchemy ORM и сохранение истории",
            "JWT с идентификатором пользователя и сроком действия",
            "Фильтрация и пагинация истории",
            "Защищенное удаление запуска",
            "Отдельный запуск двойника через GET /twin/parameters и POST /twin/simulate",
            "Справочник и расчет исторического фрахта через GET /freight/reference и POST /freight/quote",
            "Полный расчет доставки через справочники /logistics/ports, /logistics/delivery-routes, /logistics/origins и /logistics/destinations",
            "Статистическая и инженерная доставка через POST /logistics/estimate-ml и POST /logistics/calculate",
            "Региональный CIF и Netback: GET /logistics/routes, GET /logistics/cif-coverage, POST /logistics/dated-netback; прежние endpoints сохранены",
            "Учет наработки до планового обслуживания",
        ],
        "limitations": [
            "Частоты сбоев и ремонты являются синтетическими",
            "Региональный CIF: исторические наблюдения и маркированные оценки пропусков; прогноз декабрь 2026 — март 2027. При недоступном CIF Netback показывает отдельный FOB-ориентир или отсутствие данных.",
            "Остаток ресурса не является прогнозом времени до отказа",
            "Статистическая оценка доставки доступна только для снимка декабря 2026 года и не заменяет исторический CIF",
            "Срок доставки не проверен независимо по данным AIS, стоимость не является предложением перевозчика",
        ],
    }


@router.get("/health", response_model=HealthResponse)
def health() -> dict[str, str]:
    return {"status": "ok"}
