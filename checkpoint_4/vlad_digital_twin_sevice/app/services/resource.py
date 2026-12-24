"""Учет наработки и планового обслуживания без прогноза отказов."""

from __future__ import annotations

import numpy as np

from app.schemas.plant import ComponentInput


def component_results(components: list[ComponentInput], availability: np.ndarray) -> list[dict]:
    results = []
    operating_hours = 24.0 * availability.sum(axis=1)
    for component in components:
        end_hours = component.initial_operating_hours + operating_hours
        remaining = np.maximum(component.service_interval_hours - end_hours, 0.0)
        warning_level = component.service_interval_hours - component.warning_threshold_hours
        service_probability = float(np.mean(end_hours >= component.service_interval_hours))
        warning_probability = float(np.mean(end_hours >= warning_level))
        results.append({
            "component_id": component.component_id,
            "expected_operating_hours_at_end": float(end_hours.mean()),
            "expected_remaining_hours": float(remaining.mean()),
            "probability_service_interval_within_horizon": service_probability,
            "probability_service_warning_within_horizon": warning_probability,
            "interpretation": "Остаток до планового обслуживания, а не прогноз времени до отказа",
        })
    return results
