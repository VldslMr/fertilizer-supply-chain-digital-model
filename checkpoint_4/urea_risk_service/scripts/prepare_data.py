"""Проверяет данные двойника и создает веса ценовых моделей."""

from datetime import date

from app.schemas.delivery import DeliveryEstimateRequest
from app.services.delivery_adapter import delivery_ports, delivery_routes, estimate
from app.services.price_adapter import ensure_price_artifacts, latest_data_month, price_forecasts
from app.services.regional_cif_adapter import list_supported_routes, regional_cif_forecasts
from app.services.twin_adapter import get_twin


def main() -> None:
    get_twin()
    ensure_price_artifacts()
    forecasts = price_forecasts(latest_data_month())
    routes = list_supported_routes()
    regional = regional_cif_forecasts("Jubail (SA)", "Kandla (IN)", date(2023, 9, 1))
    stepan_routes = delivery_routes()
    stepan_ports = delivery_ports()
    delivery = estimate(DeliveryEstimateRequest(
        origin_port_id="QAMES",
        dest_port_id="BRPNG",
        cargo_t=40000,
    ))
    print(f"Данные готовы. Последний месяц: {latest_data_month()}")
    print(f"Прогнозов FOB: {len(forecasts)}")
    print(f"Маршрутов CIF: {len(routes)}, контрольных прогнозов: {len(regional)}")
    print(f"Портов в справочнике доставки: {len(stepan_ports)}, сценарных маршрутов: {len(stepan_routes)}")
    print(f"Контрольная оценка доставки: {delivery['estimated_cost_usd_per_t']} USD/т")


if __name__ == "__main__":
    main()
