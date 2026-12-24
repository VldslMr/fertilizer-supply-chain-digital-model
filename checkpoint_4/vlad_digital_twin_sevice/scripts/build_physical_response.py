"""Строит физическую сетку для быстрого суточного генератора."""

from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.integrations.urea_twin.physical_core import point_from_operating_parameters


def main() -> None:
    started = time.perf_counter()
    params = json.loads((ROOT / "app" / "integrations" / "artifacts" / "twin_params.json").read_text(encoding="utf-8"))
    grid = params["response_grid"]
    activity = np.asarray(grid["catalyst_activity"], dtype=float)
    pressure = np.asarray(grid["pressure_atm"], dtype=float)
    burner = np.asarray(grid["burner_heat_flux"], dtype=float)
    output_names = list(grid["outputs"])
    shape = (len(activity), len(pressure), len(burner))
    arrays = {name: np.empty(shape, dtype=float) for name in output_names}
    rows: list[dict[str, float]] = []
    combinations = list(itertools.product(activity, pressure, burner))
    total = len(combinations)

    for index, (activity_value, pressure_value, burner_value) in enumerate(combinations):
        point = point_from_operating_parameters(activity_value, pressure_value, burner_value)
        for name in output_names:
            value = float(point[name])
            if not np.isfinite(value):
                raise RuntimeError(f"Нечисловое значение {name} в точке {index}")
            arrays[name][np.unravel_index(index, shape)] = value
        rows.append({
            "catalyst_activity": activity_value,
            "pressure_atm": pressure_value,
            "burner_heat_flux": burner_value,
            **{name: float(point[name]) for name in output_names},
        })
        if (index + 1) % 50 == 0 or index + 1 == total:
            print(f"Рассчитано {index + 1} из {total}")

    if not (0.0 <= arrays["NH3_outlet_frac"]).all() or not (arrays["NH3_outlet_frac"] <= 1.0).all():
        raise RuntimeError("Доля аммиака вышла за физические границы")
    if (arrays["urea_potential"] < 0).any():
        raise RuntimeError("Потенциал выпуска стал отрицательным")

    artifact_path = ROOT / "app" / "integrations" / "artifacts" / "physical_response.npz"
    np.savez_compressed(
        artifact_path,
        catalyst_activity=activity,
        pressure_atm=pressure,
        burner_heat_flux=burner,
        model_version=np.asarray(params["model_version"]),
        **arrays,
    )
    csv_path = ROOT / "app" / "integrations" / "artifacts" / "physical_response.csv"
    pd.DataFrame(rows).to_csv(csv_path, index=False, float_format="%.10f")

    nominal = point_from_operating_parameters(
        params["nominal_operating_point"]["catalyst_activity"],
        params["nominal_operating_point"]["ammonia_pressure_atm"],
        params["nominal_operating_point"]["burner_heat_flux"],
    )
    metadata = {
        "model_version": params["model_version"],
        "grid_points": total,
        "duration_seconds": float(time.perf_counter() - started),
        "axes": {
            "catalyst_activity": activity.tolist(),
            "pressure_atm": pressure.tolist(),
            "burner_heat_flux": burner.tolist(),
        },
        "outputs": output_names,
        "nominal_point": nominal,
        "purpose": "Интерполяция относительного выпуска и аварийных показателей в суточном генераторе",
    }
    (ROOT / "app" / "integrations" / "artifacts" / "physical_response_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Сохранено: {artifact_path}")
    print(f"Сохранено: {csv_path}")
    print(f"Время расчета: {metadata['duration_seconds']:.3f} секунды")


if __name__ == "__main__":
    main()
