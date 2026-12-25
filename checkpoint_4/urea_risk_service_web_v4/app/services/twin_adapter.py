"""Подключение суточного цифрового двойника цифрового двойника."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from app.integrations.urea_twin.schemas import PlantConfig, RepairDays
from app.integrations.urea_twin.simulator import DailyTwin, scenario_summary
from app.schemas.risk import PlantInput, RiskRequest
from app.schemas.twin import TwinSimulationRequest
from app.services.resource import component_results


@lru_cache(maxsize=1)
def get_twin() -> DailyTwin:
    return DailyTwin()


def _plant_config(plant_input: PlantInput, export_route: str) -> PlantConfig:
    repairs = [
        RepairDays(failure_type=name, days=value)
        for name, value in plant_input.repair_days.items()
    ]
    region = "india" if plant_input.region.value == "asia_lng" else plant_input.region.value
    return PlantConfig(
        name=plant_input.name,
        region=region,
        capacity_t_per_day=plant_input.capacity_t_per_day,
        load_factor=plant_input.load_factor,
        catalyst_activity=plant_input.catalyst_activity,
        pressure_kpa=plant_input.pressure_kpa,
        burner_heat_flux=plant_input.burner_heat_flux,
        export_route=export_route,
        repair_days=repairs,
    )


def run_twin(request: RiskRequest):
    plant = _plant_config(
        request.plant,
        f"{request.sale.origin_port}:{request.sale.destination_port}",
    )
    result = get_twin().simulate(
        plant=plant,
        horizon_days=request.simulation.horizon_days,
        n_simulations=request.simulation.n_simulations,
        seed=request.simulation.seed,
    )
    summary = scenario_summary(result, plant)
    return plant, result, summary


def twin_parameters() -> dict:
    params = get_twin().params
    grid = params["response_grid"]
    grid_points = int(np.prod([len(grid[name]) for name in (
        "catalyst_activity",
        "pressure_atm",
        "burner_heat_flux",
    )]))
    return {
        "model_version": params["model_version"],
        "time_step_days": params["time_step_days"],
        "description": params["description"],
        "grid_points": grid_points,
        "nominal_operating_point": params["nominal_operating_point"],
        "failure_models": params["failure_models"],
        "response_grid": grid,
        "simulation": params["simulation"],
        "warnings": params["warnings"],
    }


def run_direct_twin(request: TwinSimulationRequest) -> dict:
    """Возвращает распределения и события без выгрузки большой матрицы в JSON."""
    plant = _plant_config(request.plant, "direct_twin")
    result = get_twin().simulate(
        plant=plant,
        horizon_days=request.horizon_days,
        n_simulations=request.n_simulations,
        seed=request.seed,
    )
    summary = scenario_summary(result, plant)
    availability = result.availability
    planned_output = float(plant.effective_daily_output_t)
    mean_availability = availability.mean(axis=0)
    daily = []
    for index in range(request.horizon_days):
        daily.append({
            "day": index + 1,
            "mean_availability": round(float(mean_availability[index]), 6),
            "p10_availability": round(float(np.quantile(availability[:, index], 0.10)), 6),
            "p90_availability": round(float(np.quantile(availability[:, index], 0.90)), 6),
            "expected_lost_tonnes": round(float(planned_output * (1.0 - mean_availability[index])), 3),
        })
    events = [
        event.model_dump(mode="json")
        for event in result.events[:100]
    ]
    return {
        "model_version": result.model_version,
        "plant_name": plant.name,
        "horizon_days": request.horizon_days,
        "n_simulations": request.n_simulations,
        "seed": request.seed,
        "planned_daily_output_t": round(planned_output, 3),
        "expected_downtime_days": round(float(summary["downtime_days"].mean()), 6),
        "p90_downtime_days": round(float(summary["downtime_days"].quantile(0.90)), 6),
        "expected_lost_tonnes": round(float(summary["lost_tonnes"].mean()), 3),
        "p90_lost_tonnes": round(float(summary["lost_tonnes"].quantile(0.90)), 3),
        "probability_any_failure": round(float((summary["failure_count"] > 0).mean()), 6),
        "event_count": len(result.events),
        "events_returned": len(events),
        "events_truncated": len(result.events) > len(events),
        "initial_operating_point": result.metadata["initial_operating_point"],
        "duration_seconds": result.metadata["duration_seconds"],
        "daily_availability": daily,
        "events": events,
        "components": component_results(request.components, availability),
        "warnings": result.warnings,
    }
