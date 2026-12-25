"""Сквозной расчет потерянной маржи и рисковых показателей."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

from app.schemas.risk import RiskRequest, RiskResponse, SaleBasis
from app.services.freight_adapter import calculate_route_freight, latest_bdi
from app.services.price_adapter import (
    brent_at,
    energy_coefficient,
    latest_data_month,
    price_forecasts,
    regional_gas,
)
from app.services.regional_cif_adapter import dated_cif_prices
from app.integrations.regional_cif_rolling.rolling_service import fob_forecasts as rolling_fob
from app.integrations.regional_cif_rolling.dated_service import risk_months
from app.services.resource import component_results
from app.services.trade_adapter import market_context
from app.services.twin_adapter import run_twin


def _month_shift(month: date, shift: int) -> date:
    return (pd.Timestamp(month).replace(day=1) + pd.DateOffset(months=shift)).date()


def _metrics(losses: np.ndarray, price_case: str) -> dict[str, Any]:
    expected = float(np.mean(losses))
    var95 = float(np.quantile(losses, 0.95))
    tail = losses[losses >= var95]
    cvar95 = float(np.mean(tail)) if len(tail) else var95
    return {
        "price_case": price_case,
        "expected_loss_usd": round(expected, 2),
        "var95_usd": round(var95, 2),
        "cvar95_usd": round(cvar95, 2),
        "additional_hedge_usd": round(max(var95 - expected, 0.0), 2),
    }


def _losses_for_case(
    request: RiskRequest,
    availability: np.ndarray,
    planned_output: float,
    forecasts: list[dict],
    case: str,
    start_date: date,
    energy_cost: float,
    freight_cost: float,
    regional_cif: list[dict] | None = None,
) -> tuple[np.ndarray, list[dict]]:
    forecast_by_horizon = {int(item["horizon"]): item for item in forecasts}
    regional_by_horizon = {
        int(item["horizon"]): item for item in (regional_cif or [])
    }
    margins = []
    n_months = len(risk_months(request.simulation.as_of, request.simulation.horizon_days))
    # With automatic CIF, display/use exactly the months actually covered.
    # Preserve the three-column legacy view for other bases; cover a fourth if 90 days span it.
    count = n_months if regional_cif is not None else max(3, n_months)
    covered_months = [_month_shift(start_date, i) for i in range(count)]
    for index, month in enumerate(covered_months, start=1):
        if request.sale.basis == SaleBasis.fob:
            sale_price = float(forecast_by_horizon[index][case])
        elif regional_cif is not None:
            sale_price = float(regional_by_horizon[index][case])
        else:
            if request.sale.cif_price_usd_per_t is None:
                raise ValueError(
                    "Для этой даты и маршрута укажите cif_price_usd_per_t или внешний прогноз"
                )
            sale_price = float(request.sale.cif_price_usd_per_t)
        margin = sale_price - energy_cost - freight_cost
        margins.append({
            "month": month,
            "forecast_horizon": index,
            "sale_price_usd_per_t": round(sale_price, 2),
            "energy_cost_usd_per_t": round(energy_cost, 2),
            "freight_usd_per_t": round(freight_cost, 2),
            "margin_usd_per_t": round(margin, 2),
        })
    daily_margin = np.empty(request.simulation.horizon_days, dtype=float)
    for day_index in range(request.simulation.horizon_days):
        current = start_date + timedelta(days=day_index)
        horizon = (current.year - start_date.year) * 12 + current.month - start_date.month + 1
        daily_margin[day_index] = margins[horizon - 1]["margin_usd_per_t"]
    lost_tonnes = planned_output * (1.0 - availability)
    losses = (lost_tonnes * np.maximum(daily_margin, 0.0)).sum(axis=1)
    return losses, margins


def calculate_risk(request: RiskRequest, run_id: str) -> RiskResponse:
    as_of = request.simulation.as_of
    if as_of > latest_data_month():
        raise KeyError(f"Рыночные данные заканчиваются {latest_data_month()}")
    start_date = _month_shift(as_of, 1)
    end_date = start_date + timedelta(days=request.simulation.horizon_days - 1)

    forecasts = price_forecasts(as_of)
    # Rare 90-day runs starting in February span a fourth calendar month.
    # Use the separately tested H4 only for supported months in that case.
    if request.sale.basis == SaleBasis.fob and len(risk_months(as_of, request.simulation.horizon_days)) == 4:
        forecasts = rolling_fob(as_of)
    gas = regional_gas(request.plant.region.value, as_of)
    coefficient, coefficient_source = energy_coefficient(
        request.plant.region.value,
        request.plant.technology,
    )
    energy_cost = coefficient * float(gas["usd_per_mmbtu"])

    regional_cif = None
    sale_price_source = "Мировой FOB P50, ценовая модель"
    if request.sale.basis == SaleBasis.cif:
        if request.sale.cif_price_usd_per_t is not None:
            sale_price_source = "Ручной сценарный CIF пользователя"
        else:
            regional_cif = dated_cif_prices(
                request.sale.origin_port,
                request.sale.destination_port,
                as_of, request.simulation.horizon_days,
            )
            kinds = {r["source_kind"] for r in regional_cif}
            sale_price_source = (
                "Фактический региональный CIF (UN Comtrade)" if kinds == {"actual"}
                else "Региональный CIF: прогноз" if kinds == {"forecast"}
                else "Региональный CIF: факт и/или маркированная модельная оценка"
            )

    freight = None
    freight_cost = 0.0
    if request.sale.basis == SaleBasis.cif:
        bdi = request.simulation.bdi
        if bdi is None:
            bdi, _ = latest_bdi(as_of)
        brent = request.simulation.brent or brent_at(as_of)
        freight = calculate_route_freight(
            origin=request.sale.origin_port,
            destination=request.sale.destination_port,
            scenario=request.sale.route_scenario,
            vessel_class=request.sale.vessel_class,
            bdi=bdi,
            brent=brent,
            war_gulf_pct=request.sale.war_gulf_pct,
            war_red_sea_pct=request.sale.war_red_sea_pct,
            extra_wait_days=request.sale.extra_wait_days,
        )
        freight_cost = float(freight["total_usd_per_t"])

    plant, twin_result, twin_summary = run_twin(request)
    planned_output = float(plant.effective_daily_output_t)

    base_case = "point_cif" if regional_cif is not None else "p50"
    base_losses, monthly_margins = _losses_for_case(
        request,
        twin_result.availability,
        planned_output,
        forecasts,
        base_case,
        start_date,
        energy_cost,
        freight_cost,
        regional_cif,
    )
    sensitivity = []
    for case in ("p10", "p50", "p90"):
        losses, _ = _losses_for_case(
            request,
            twin_result.availability,
            planned_output,
            forecasts,
            case,
            start_date,
            energy_cost,
            freight_cost,
            regional_cif,
        )
        sensitivity.append(_metrics(losses, case))

    if request.sale.basis == SaleBasis.fob:
        base_assumption = "Основной VaR и CVaR рассчитаны по сценариям доступности при фиксированной цене FOB P50"
    elif regional_cif is not None:
        base_assumption = "Основной VaR и CVaR рассчитаны по сценариям доступности при точечном региональном CIF"
    else:
        base_assumption = "Основной VaR и CVaR рассчитаны по сценариям доступности при фиксированной ручной цене CIF"
    assumptions = [
        base_assumption,
        "Месячный прогноз цены постоянен внутри соответствующего календарного месяца",
        "Цена газа и маршрутный фрахт постоянны внутри горизонта",
        "Потеря представляет собой потерянную маржу без ремонта, постоянных расходов и налогов",
        "Цена P10, P50 и P90 используется для отдельного анализа чувствительности, а не как совместная ценовая траектория",
        f"Коэффициент расхода энергии: {coefficient_source}",
        f"Соответствие региона цене энергии: {request.plant.region.value} в {gas['region']}",
    ]
    if request.sale.basis == SaleBasis.fob:
        assumptions.append("При FOB морской фрахт не вычитается, поскольку его оплачивает покупатель")
    else:
        if regional_cif is not None:
            assumptions.append("Региональный CIF является средней таможенной стоимостью страны, а не фактической ценой отгрузки завода")
        else:
            assumptions.append("CIF является сценарным входом пользователя, а не маршрутным прогнозом")
        assumptions.append("При CIF маршрутный фрахт вычитается ровно один раз")
    warnings = list(twin_result.warnings)
    warnings.extend([
        "Частоты сбоев и длительности ремонтов являются синтетическими параметрами первой версии",
        "На горизонтах 2 и 3 месяца ценовые интервалы имеют ограниченное историческое покрытие",
    ])
    if regional_cif is not None:
        if any(r["source_kind"] == "actual" for r in regional_cif):
            warnings.append("Исторический CIF использует известный фактический результат: это ретроспективный расчет, не прогноз, доступный в прошлом. Фактическая цена фиксирована во всех сценариях.")
        if any(r["source_kind"] == "historical_estimate" for r in regional_cif):
            warnings.append("Пропуски исторического CIF оценены моделью и явно обозначены, не являются наблюдениями.")
        if any(r["source_kind"] == "forecast" for r in regional_cif):
            warnings.append("Прогноз CIF ограничен четырьмя месяцами (декабрь 2026 — март 2027), интервалы не гарантируют будущую точность.")
    else:
        warnings.append("Страновые объемы и исторический маршрутный CIF не влияют на денежный результат в выбранном режиме")

    response = RiskResponse(
        run_id=run_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        status="completed",
        plant_name=request.plant.name,
        sale_basis=request.sale.basis,
        start_date=start_date,
        end_date=end_date,
        horizon_days=request.simulation.horizon_days,
        n_simulations=request.simulation.n_simulations,
        seed=request.simulation.seed,
        expected_downtime_days=round(float(twin_summary["downtime_days"].mean()), 6),
        expected_lost_tonnes=round(float(twin_summary["lost_tonnes"].mean()), 3),
        probability_any_failure=round(float((twin_summary["failure_count"] > 0).mean()), 6),
        planned_daily_output_t=round(planned_output, 3),
        energy_coefficient_mmbtu_per_t=round(coefficient, 4),
        gas_price_usd_per_mmbtu=round(float(gas["usd_per_mmbtu"]), 4),
        freight=freight,
        monthly_margins=monthly_margins,
        base_result=_metrics(base_losses, base_case),
        price_sensitivity=sensitivity,
        components=component_results(request.components, twin_result.availability),
        trade_context=market_context(request.sale.origin_port, request.sale.destination_port),
        forecasts=forecasts,
        model_versions={
            "twin": twin_result.model_version,
            "price": ", ".join(item["model_version"] for item in forecasts),
            "regional_cif": (
                ", ".join(item["model"] for item in regional_cif)
                if regional_cif is not None
                else "not_used"
            ),
            "service": "risk:1.3.1",
        },
        assumptions=assumptions,
        warnings=warnings,
        sale_price_source=sale_price_source,
        regional_cif_forecasts=regional_cif,
    )
    return response
