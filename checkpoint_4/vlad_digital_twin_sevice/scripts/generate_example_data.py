"""Создает воспроизводимый пример суточных сценариев двойника."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.integrations.urea_twin import DailyTwin, PlantConfig, export_result, scenario_summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Генерация суточных сценариев доступности")
    parser.add_argument("--horizon-days", type=int, default=90)
    parser.add_argument("--n-simulations", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "data")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    plant = PlantConfig(
        name="Demo plant",
        region="middle_east",
        capacity_t_per_day=3500,
        load_factor=0.9,
        catalyst_activity=1.0,
        export_route="qatar_india",
    )
    request = {
        "plant": plant.model_dump(mode="json"),
        "horizon_days": args.horizon_days,
        "n_simulations": args.n_simulations,
        "seed": args.seed,
    }
    twin = DailyTwin()
    result = twin.simulate(
        plant=plant,
        horizon_days=args.horizon_days,
        n_simulations=args.n_simulations,
        seed=args.seed,
    )
    metadata = export_result(result, plant, args.output_dir)
    (args.output_dir / "example_request.json").write_text(
        json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary = scenario_summary(result, plant)
    event_losses = float(sum(event.lost_tonnes for event in result.events))
    matrix_losses = float(summary["lost_tonnes"].sum())
    if not np.isclose(event_losses, matrix_losses, rtol=1e-10, atol=1e-6):
        raise RuntimeError("Потери по событиям не совпали с потерями по суточной матрице")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    print(f"Баланс потерянных тонн: {matrix_losses:.6f}")
    print(f"Каталог данных: {args.output_dir}")


if __name__ == "__main__":
    main()
