from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from app.integrations.urea_twin import DailyTwin, PlantConfig, RepairDays, export_result, scenario_summary
from app.integrations.urea_twin.simulator import DEFAULT_PARAMS_PATH, DEFAULT_RESPONSE_PATH
from app.services.twin_adapter import get_twin


def make_plant(**changes) -> PlantConfig:
    values = {
        "name": "Test plant",
        "region": "middle_east",
        "capacity_t_per_day": 1000.0,
        "load_factor": 0.9,
        "catalyst_activity": 1.0,
        "export_route": "test_route",
    }
    values.update(changes)
    return PlantConfig(**values)


class DailyTwinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.twin = DailyTwin()

    def test_response_grid_is_finite(self) -> None:
        self.assertEqual(len(self.twin.surface.axes), 3)
        self.assertIn("urea_potential", self.twin.surface.outputs)
        for values in self.twin.surface.outputs.values():
            self.assertTrue(np.isfinite(values).all())

    def test_reproducibility(self) -> None:
        plant = make_plant()
        first = self.twin.simulate(plant, 90, 50, seed=123)
        second = self.twin.simulate(plant, 90, 50, seed=123)
        np.testing.assert_array_equal(first.availability, second.availability)
        self.assertEqual(
            [event.model_dump(mode="json") for event in first.events],
            [event.model_dump(mode="json") for event in second.events],
        )

    def test_zero_failure_rates(self) -> None:
        params = json.loads(DEFAULT_PARAMS_PATH.read_text(encoding="utf-8"))
        for config in params["failure_models"].values():
            config["annual_event_rate"] = 0.0
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "params.json"
            path.write_text(json.dumps(params), encoding="utf-8")
            twin = DailyTwin(path, DEFAULT_RESPONSE_PATH)
            result = twin.simulate(make_plant(), 90, 25, seed=1)
        np.testing.assert_array_equal(result.availability, np.ones((25, 90)))
        self.assertEqual(result.events, [])

    def test_losses_reconcile_with_events(self) -> None:
        plant = make_plant(capacity_t_per_day=3500)
        result = self.twin.simulate(plant, 90, 200, seed=7)
        summary = scenario_summary(result, plant)
        matrix_losses = float(summary["lost_tonnes"].sum())
        event_losses = float(sum(event.lost_tonnes for event in result.events))
        self.assertTrue(np.isclose(matrix_losses, event_losses, rtol=1e-10, atol=1e-6))

    def test_partial_availability_and_fractional_repair(self) -> None:
        result = self.twin.simulate(make_plant(), 90, 200, seed=7)
        self.assertTrue(((result.availability > 0) & (result.availability < 1)).any())
        self.assertTrue((result.availability == 0).any())
        fractional = [
            event for event in result.events
            if event.repair_days == 1.5 and event.observed_repair_days == 1.5
        ]
        self.assertTrue(fractional)
        event = fractional[0]
        last_repair_day = int(np.ceil(event.repair_start_day - 1 + event.repair_days)) - 1
        self.assertAlmostEqual(float(result.availability[event.simulation_index, last_repair_day]), 0.5)

    def test_repair_override(self) -> None:
        plant = make_plant(repair_days=[
            RepairDays(failure_type="catalyst_aging", days=2.5),
            RepairDays(failure_type="heat_loss", days=2.5),
            RepairDays(failure_type="pressure_drop", days=2.5),
        ])
        result = self.twin.simulate(plant, 90, 100, seed=9)
        self.assertTrue(result.events)
        self.assertTrue(all(event.repair_days == 2.5 for event in result.events))

    def test_capacity_scales_losses_not_availability(self) -> None:
        first_plant = make_plant(capacity_t_per_day=1000)
        second_plant = make_plant(capacity_t_per_day=2000)
        first = self.twin.simulate(first_plant, 90, 50, seed=11)
        second = self.twin.simulate(second_plant, 90, 50, seed=11)
        np.testing.assert_array_equal(first.availability, second.availability)
        first_losses = scenario_summary(first, first_plant)["lost_tonnes"].to_numpy()
        second_losses = scenario_summary(second, second_plant)["lost_tonnes"].to_numpy()
        np.testing.assert_allclose(second_losses, 2 * first_losses, rtol=1e-12)

    def test_thousand_scenarios_performance(self) -> None:
        result = self.twin.simulate(make_plant(), 90, 1000, seed=20261214)
        self.assertLess(result.metadata["duration_seconds"], 5.0)
        self.assertEqual(result.availability.shape, (1000, 90))

    def test_service_adapter(self) -> None:
        result = get_twin().simulate(make_plant(), 30, 20, seed=15)
        self.assertEqual(result.availability.shape, (20, 30))

    def test_invalid_initial_accident_state(self) -> None:
        plant = make_plant(pressure_kpa=180 * 101.325)
        with self.assertRaisesRegex(ValueError, "аварийным порогом"):
            self.twin.simulate(plant, 90, 10, seed=1)

    def test_invalid_schema(self) -> None:
        with self.assertRaises(ValidationError):
            RepairDays(failure_type="heat_loss", days=-1)
        with self.assertRaises(ValidationError):
            make_plant(repair_days=[
                {"failure_type": "heat_loss", "days": 2},
                {"failure_type": "heat_loss", "days": 3},
            ])

    def test_export(self) -> None:
        plant = make_plant()
        result = self.twin.simulate(plant, 90, 10, seed=5)
        with tempfile.TemporaryDirectory() as directory:
            metadata = export_result(result, plant, directory)
            self.assertEqual(metadata["daily_rows"], 900)
            self.assertTrue((Path(directory) / "daily_availability.csv").exists())
            self.assertTrue((Path(directory) / "failure_events.csv").exists())
            self.assertTrue((Path(directory) / "scenario_summary.csv").exists())


class PhysicalCoreTests(unittest.TestCase):
    def test_nominal_physical_point(self) -> None:
        from app.integrations.urea_twin.physical_core import point_from_operating_parameters

        point = point_from_operating_parameters(1.0, 217.0, 6_000_000.0)
        self.assertAlmostEqual(point["urea_potential"], 55.47101248100948, places=8)
        self.assertAlmostEqual(point["Pressure"], 217.0, places=8)
        self.assertTrue(np.isfinite(list(point.values())).all())


if __name__ == "__main__":
    unittest.main()
