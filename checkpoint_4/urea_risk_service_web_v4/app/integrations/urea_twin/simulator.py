"""Быстрый суточный генератор доступности и событий."""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.interpolate import RegularGridInterpolator

from .schemas import FailureEvent, FailureType, PlantConfig, SimulationResult

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PARAMS_PATH = PROJECT_ROOT / "artifacts" / "twin_params.json"
DEFAULT_RESPONSE_PATH = PROJECT_ROOT / "artifacts" / "physical_response.npz"


class PhysicalResponseSurface:
    """Трехмерная интерполяция заранее рассчитанных физических режимов."""

    def __init__(self, path: str | Path = DEFAULT_RESPONSE_PATH) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(
                f"Нет файла {self.path}. Сначала запустите scripts/build_physical_response.py"
            )
        with np.load(self.path, allow_pickle=False) as data:
            self.axes = (
                data["catalyst_activity"].astype(float),
                data["pressure_atm"].astype(float),
                data["burner_heat_flux"].astype(float),
            )
            self.outputs = {
                name: data[name].astype(float)
                for name in data.files
                if name not in {"catalyst_activity", "pressure_atm", "burner_heat_flux", "model_version"}
            }
            self.model_version = str(data["model_version"]) if "model_version" in data.files else ""
        if not self.outputs:
            raise ValueError("Физическая сетка не содержит выходных величин")
        expected_shape = tuple(len(axis) for axis in self.axes)
        for name, values in self.outputs.items():
            if values.shape != expected_shape:
                raise ValueError(f"Неверная форма сетки {name}: {values.shape}, ожидалась {expected_shape}")
            if not np.isfinite(values).all():
                raise ValueError(f"Физическая сетка {name} содержит нечисловые значения")
        self._interpolators = {
            name: RegularGridInterpolator(self.axes, values, bounds_error=False, fill_value=None)
            for name, values in self.outputs.items()
        }

    @property
    def lower_bounds(self) -> np.ndarray:
        return np.asarray([axis[0] for axis in self.axes], dtype=float)

    @property
    def upper_bounds(self) -> np.ndarray:
        return np.asarray([axis[-1] for axis in self.axes], dtype=float)

    def clip_points(self, points: np.ndarray) -> tuple[np.ndarray, bool]:
        clipped = np.clip(np.asarray(points, dtype=float), self.lower_bounds, self.upper_bounds)
        was_clipped = not np.allclose(clipped, points, rtol=0, atol=1e-10)
        return clipped, was_clipped

    def evaluate(self, points: np.ndarray) -> dict[str, np.ndarray]:
        clipped, _ = self.clip_points(points)
        return {name: np.asarray(interpolator(clipped), dtype=float) for name, interpolator in self._interpolators.items()}


class DailyTwin:
    """Суточная модель эксплуатации поверх сохраненной физической сетки."""

    def __init__(
        self,
        params_path: str | Path = DEFAULT_PARAMS_PATH,
        response_path: str | Path = DEFAULT_RESPONSE_PATH,
    ) -> None:
        self.params_path = Path(params_path)
        self.params: dict[str, Any] = json.loads(self.params_path.read_text(encoding="utf-8"))
        if float(self.params["time_step_days"]) != 1.0:
            raise ValueError("Эта версия генератора поддерживает только суточный шаг")
        self.surface = PhysicalResponseSurface(response_path)
        self.model_version = str(self.params["model_version"])
        self.failure_order = tuple(FailureType)

    def _initial_point(self, plant: PlantConfig) -> tuple[np.ndarray, bool]:
        point = np.asarray(
            [plant.catalyst_activity, plant.ammonia_pressure_atm, plant.effective_burner_heat_flux],
            dtype=float,
        )
        return self.surface.clip_points(point)

    def _state_path(self, initial: np.ndarray, failure_type: FailureType, severity: float, progress: np.ndarray) -> np.ndarray:
        points = np.repeat(initial.reshape(1, 3), len(progress), axis=0)
        p = np.asarray(progress, dtype=float)
        if failure_type == FailureType.catalyst_aging:
            points[:, 0] = initial[0] * (1.0 - severity * p)
        elif failure_type == FailureType.heat_loss:
            points[:, 2] = initial[2] * (1.0 - severity * p)
        elif failure_type == FailureType.pressure_drop:
            points[:, 1] = initial[1] * (1.0 - severity * p)
        else:
            raise ValueError(f"Неизвестный тип сбоя: {failure_type}")
        return points

    def _accident_progress(
        self,
        initial: np.ndarray,
        failure_type: FailureType,
        severity: float,
    ) -> tuple[float, bool, bool]:
        path_points = int(self.params["simulation"]["accident_path_points"])
        progress = np.linspace(0.0, 1.0, path_points)
        raw_points = self._state_path(initial, failure_type, severity, progress)
        points, clipped = self.surface.clip_points(raw_points)
        values = self.surface.evaluate(points)
        config = self.params["failure_models"][failure_type.value]
        sensor = str(config["accident_sensor"])
        threshold = float(config["accident_threshold"])
        direction = str(config["accident_direction"])
        signal = values[sensor]
        crossed = signal <= threshold if direction == "below" else signal >= threshold
        indices = np.flatnonzero(crossed)
        if len(indices) == 0:
            return 1.0, clipped, True
        index = int(indices[0])
        if index == 0:
            return 0.0, clipped, False
        previous = index - 1
        y0, y1 = float(signal[previous]), float(signal[index])
        fraction = 0.0 if math.isclose(y0, y1) else (y0 - threshold) / (y0 - y1)
        fraction = float(np.clip(fraction, 0.0, 1.0))
        accident_progress = float(progress[previous] + fraction * (progress[index] - progress[previous]))
        return accident_progress, clipped, False

    def _daily_profile(
        self,
        initial: np.ndarray,
        initial_potential: float,
        failure_type: FailureType,
        severity: float,
        degradation_days: int,
        accident_progress: float,
    ) -> tuple[np.ndarray, bool]:
        if degradation_days == 1:
            progress = np.asarray([accident_progress], dtype=float)
        else:
            progress = np.linspace(0.0, accident_progress, degradation_days)
        raw_points = self._state_path(initial, failure_type, severity, progress)
        points, clipped = self.surface.clip_points(raw_points)
        values = self.surface.evaluate(points)
        relative_output = values["urea_potential"] / initial_potential
        profile = np.clip(relative_output, 0.0, 1.0)
        profile = np.minimum.accumulate(profile)
        return profile, clipped

    def simulate(
        self,
        plant: PlantConfig,
        horizon_days: int,
        n_simulations: int,
        seed: int | None = None,
    ) -> SimulationResult:
        """Создает матрицу доступности и список событий для всех сценариев."""
        started = time.perf_counter()
        if not isinstance(plant, PlantConfig):
            plant = PlantConfig.model_validate(plant)
        if not 1 <= horizon_days <= 90:
            raise ValueError("Горизонт суточного генератора должен находиться от 1 до 90 суток")
        if not 1 <= n_simulations <= 10_000:
            raise ValueError("Число сценариев должно находиться от 1 до 10000")

        rng = np.random.default_rng(seed)
        dtype = np.dtype(self.params["simulation"].get("availability_dtype", "float64"))
        availability = np.ones((n_simulations, horizon_days), dtype=dtype)
        events: list[FailureEvent] = []
        warnings = list(self.params.get("warnings", []))

        initial, initial_clipped = self._initial_point(plant)
        if initial_clipped:
            warnings.append("Исходный режим выходит за границы физической сетки и приведен к ближайшей границе")
        initial_values = self.surface.evaluate(initial.reshape(1, 3))
        initial_potential = float(initial_values["urea_potential"][0])
        if not np.isfinite(initial_potential) or initial_potential <= 0:
            raise ValueError("Физическая сетка дала неположительный исходный выпуск")
        initial_violations = []
        for failure_type in self.failure_order:
            config = self.params["failure_models"][failure_type.value]
            sensor = str(config["accident_sensor"])
            threshold = float(config["accident_threshold"])
            value = float(initial_values[sensor][0])
            crossed = value <= threshold if config["accident_direction"] == "below" else value >= threshold
            if crossed:
                initial_violations.append(f"{sensor}={value:.6g}, порог {threshold:.6g}")
        if initial_violations:
            details = "; ".join(initial_violations)
            raise ValueError(f"Исходный режим уже находится за аварийным порогом: {details}")

        rates = np.asarray(
            [float(self.params["failure_models"][item.value]["annual_event_rate"]) / 365.0 for item in self.failure_order],
            dtype=float,
        )
        if (rates < 0).any():
            raise ValueError("Годовая интенсивность сбоя не может быть отрицательной")
        total_rate = float(rates.sum())
        daily_event_probability = 0.0 if total_rate == 0 else float(1.0 - np.exp(-total_rate))
        type_probabilities = None if total_rate == 0 else rates / total_rate
        repair_overrides = {
            item.failure_type: float(item.days)
            for item in (plant.repair_days or [])
        }
        max_events = int(self.params["simulation"]["max_events_per_scenario"])
        path_clipped = False
        missed_accidents = 0
        truncated_scenarios = 0
        effective_output = plant.effective_daily_output_t

        for simulation_index in range(n_simulations):
            if daily_event_probability == 0:
                continue
            current_day = 0
            event_count = 0
            while current_day < horizon_days and event_count < max_events:
                waiting_days = int(rng.geometric(daily_event_probability))
                start = current_day + waiting_days - 1
                if start >= horizon_days:
                    break
                type_index = int(rng.choice(len(self.failure_order), p=type_probabilities))
                failure_type = self.failure_order[type_index]
                config = self.params["failure_models"][failure_type.value]
                severity = float(rng.uniform(float(config["severity_min"]), float(config["severity_max"])))
                degradation_days = int(rng.integers(
                    int(config["degradation_days_min"]),
                    int(config["degradation_days_max"]) + 1,
                ))
                repair_days = repair_overrides.get(failure_type, float(config["default_repair_days"]))
                accident_progress, accident_clipped, missed = self._accident_progress(
                    initial, failure_type, severity
                )
                path_clipped = path_clipped or accident_clipped
                missed_accidents += int(missed)
                profile, profile_clipped = self._daily_profile(
                    initial,
                    initial_potential,
                    failure_type,
                    severity,
                    degradation_days,
                    accident_progress,
                )
                path_clipped = path_clipped or profile_clipped

                observed_degradation = min(degradation_days, horizon_days - start)
                degradation_slice = slice(start, start + observed_degradation)
                availability[simulation_index, degradation_slice] = np.minimum(
                    availability[simulation_index, degradation_slice],
                    profile[:observed_degradation],
                )
                repair_start = start + degradation_days
                repair_end = repair_start + repair_days
                observed_repair_days = 0.0
                if repair_start < horizon_days:
                    first_repair_day = max(0, repair_start)
                    last_repair_day = min(horizon_days, int(math.ceil(repair_end)))
                    for day in range(first_repair_day, last_repair_day):
                        overlap = max(0.0, min(day + 1.0, repair_end) - max(float(day), float(repair_start)))
                        repair_availability = 1.0 - min(1.0, overlap)
                        availability[simulation_index, day] = min(
                            float(availability[simulation_index, day]), repair_availability
                        )
                    observed_repair_days = max(
                        0.0,
                        min(float(horizon_days), repair_end) - max(0.0, float(repair_start)),
                    )
                    observed_repair_days = min(repair_days, observed_repair_days)

                observed_end = min(horizon_days, max(start + observed_degradation, int(math.ceil(min(repair_end, horizon_days)))))
                if observed_end <= start:
                    observed_end = min(horizon_days, start + 1)
                affected = availability[simulation_index, start:observed_end]
                lost_tonnes = float(effective_output * np.sum(1.0 - affected))
                events.append(FailureEvent(
                    simulation_index=simulation_index,
                    failure_type=failure_type,
                    start_day=start + 1,
                    degradation_days=degradation_days,
                    repair_start_day=repair_start + 1,
                    repair_days=repair_days,
                    observed_repair_days=observed_repair_days,
                    end_day=float(observed_end),
                    severity=severity,
                    min_availability=float(affected.min()),
                    lost_tonnes=lost_tonnes,
                ))

                event_count += 1
                if repair_start >= horizon_days:
                    break
                current_day = max(current_day + 1, int(math.ceil(repair_end)))
            if event_count >= max_events and current_day < horizon_days:
                truncated_scenarios += 1

        if path_clipped:
            warnings.append("Некоторые траектории выходят за физическую сетку, значения на границе используются как предельные")
        if missed_accidents:
            warnings.append(
                f"В {missed_accidents} событиях аварийный порог не достигнут внутри сетки, ремонт начинается после заданного развития сбоя"
            )
        if truncated_scenarios:
            warnings.append(f"В {truncated_scenarios} сценариях достигнут предел числа событий")

        warnings = list(dict.fromkeys(warnings))
        result = SimulationResult(
            availability=availability,
            events=events,
            horizon_days=horizon_days,
            n_simulations=n_simulations,
            seed=seed,
            model_version=self.model_version,
            warnings=warnings,
            metadata={
                "plant_name": plant.name,
                "effective_daily_output_t": effective_output,
                "initial_operating_point": {
                    "catalyst_activity": float(initial[0]),
                    "ammonia_pressure_atm": float(initial[1]),
                    "burner_heat_flux": float(initial[2]),
                },
                "event_count": len(events),
            },
        )
        result.validate()
        result.metadata["duration_seconds"] = float(time.perf_counter() - started)
        return result


def scenario_summary(result: SimulationResult, plant: PlantConfig) -> pd.DataFrame:
    """Возвращает одну строку суточных итогов для каждого сценария."""
    lost_tonnes = plant.effective_daily_output_t * (1.0 - result.availability).sum(axis=1)
    downtime_days = (1.0 - result.availability).sum(axis=1)
    counts = Counter(event.simulation_index for event in result.events)
    return pd.DataFrame({
        "simulation_index": np.arange(result.n_simulations, dtype=int),
        "downtime_days": downtime_days,
        "lost_tonnes": lost_tonnes,
        "failure_count": [counts.get(index, 0) for index in range(result.n_simulations)],
    })


def availability_frame(result: SimulationResult, plant: PlantConfig) -> pd.DataFrame:
    """Переводит матрицу доступности в длинную таблицу."""
    availability = result.availability.reshape(-1)
    return pd.DataFrame({
        "simulation_index": np.repeat(np.arange(result.n_simulations, dtype=int), result.horizon_days),
        "day": np.tile(np.arange(1, result.horizon_days + 1, dtype=int), result.n_simulations),
        "availability": availability,
        "lost_tonnes": plant.effective_daily_output_t * (1.0 - availability),
    })


def events_frame(result: SimulationResult) -> pd.DataFrame:
    columns = list(FailureEvent.model_fields)
    if not result.events:
        return pd.DataFrame(columns=columns)
    frame = pd.DataFrame([event.model_dump(mode="json") for event in result.events])
    return frame[columns]


def export_result(result: SimulationResult, plant: PlantConfig, output_dir: str | Path) -> dict[str, Any]:
    """Сохраняет три таблицы и метаданные для общего модуля риска."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    daily = availability_frame(result, plant)
    events = events_frame(result)
    summary = scenario_summary(result, plant)
    daily.to_csv(output / "daily_availability.csv", index=False, float_format="%.8f")
    events.to_csv(output / "failure_events.csv", index=False, float_format="%.8f")
    summary.to_csv(output / "scenario_summary.csv", index=False, float_format="%.8f")
    probabilities = summary["failure_count"].to_numpy() > 0
    metadata = {
        "model_version": result.model_version,
        "seed": result.seed,
        "horizon_days": result.horizon_days,
        "n_simulations": result.n_simulations,
        "duration_seconds": result.metadata["duration_seconds"],
        "daily_rows": int(len(daily)),
        "event_rows": int(len(events)),
        "probability_any_failure": float(probabilities.mean()),
        "expected_downtime_days": float(summary["downtime_days"].mean()),
        "p90_downtime_days": float(summary["downtime_days"].quantile(0.9)),
        "expected_lost_tonnes": float(summary["lost_tonnes"].mean()),
        "warnings": result.warnings,
        "plant": plant.model_dump(mode="json"),
    }
    (output / "generation_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return metadata
