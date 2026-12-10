"""Обучение и сохранение моделей для приложения.

Запуск из корня проекта:
    python scripts/train_models.py

Приложение само обучение не выполняет. Оно читает готовые файлы из assets.
"""
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import GridSearchCV, GroupKFold, train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "urea_ml_dataset.csv"
ASSETS = ROOT / "assets"
SEED = 42
SPLIT_SEED = 123
CLASS_NAMES = ["normal", "catalyst_aging", "heat_loss", "pressure_drop"]
SENSORS = [
    "T_reformer_out", "T_bed1", "T_bed2", "T_bed3", "Pressure",
    "NH3_outlet_frac", "CH4_slip", "Delta_P", "Burner_load", "CH4_feed",
    "Steam_feed", "Reformer_pressure",
]
FEATURES = [f"{sensor}__{stat}" for sensor in SENSORS
            for stat in ["last", "mean", "std", "trend"]]


def threshold_baseline(row):
    if row["Pressure__last"] <= 190.0:
        return "pressure_drop"
    if row["T_reformer_out__last"] <= 1030.0:
        return "heat_loss"
    if row["NH3_outlet_frac__last"] <= 0.115:
        return "catalyst_aging"
    return "normal"


def early_warning_rows(test_data, pred, model_name):
    scored = test_data[["run_id", "step", "run_class", "fault_start", "accident_step"]].copy()
    scored["prediction"] = pred
    rows = []
    for run_id, group in scored.groupby("run_id"):
        fault_type = group["run_class"].iloc[0]
        if fault_type == "normal":
            continue
        start = int(group["fault_start"].iloc[0])
        accident = int(group["accident_step"].iloc[0])
        alarms = group.loc[
            (group["step"] >= start) & (group["prediction"] == fault_type), "step"
        ]
        first = alarms.min() if len(alarms) else np.nan
        rows.append({
            "model": model_name,
            "run_id": int(run_id),
            "fault_type": fault_type,
            "detected": bool(pd.notna(first)),
            "lead_time": float(accident - first) if pd.notna(first) else np.nan,
        })
    return pd.DataFrame(rows)


def false_alarm_row(test_data, pred, model_name):
    scored = test_data[["run_id", "run_class"]].copy()
    scored["prediction"] = pred
    normal = scored[scored["run_class"] == "normal"]
    per_run = normal.groupby("run_id")["prediction"].apply(lambda s: (s != "normal").any())
    return {
        "model": model_name,
        "normal_runs": int(len(per_run)),
        "run_false_alarm_rate": float(per_run.mean()),
        "window_false_alarm_rate": float((normal["prediction"] != "normal").mean()),
    }


def clean_report(report):
    cleaned = {}
    for label, values in report.items():
        if isinstance(values, dict):
            cleaned[label] = {
                key: (float(value) if isinstance(value, (float, np.floating)) else int(value))
                for key, value in values.items()
            }
        else:
            cleaned[label] = float(values)
    return cleaned


def main():
    ASSETS.mkdir(exist_ok=True)
    df = pd.read_csv(DATA_PATH)
    run_table = df[["run_id", "run_class"]].drop_duplicates()
    train_ids, test_ids = train_test_split(
        run_table["run_id"].to_numpy(),
        test_size=0.25,
        random_state=SPLIT_SEED,
        stratify=run_table["run_class"].to_numpy(),
    )
    train_df = df[df["run_id"].isin(train_ids)].reset_index(drop=True)
    test_df = df[df["run_id"].isin(test_ids)].reset_index(drop=True)
    assert set(train_df["run_id"]).isdisjoint(set(test_df["run_id"]))
    assert len(train_ids) == 75 and len(test_ids) == 25
    assert len(FEATURES) == 48

    x_train = train_df[FEATURES]
    y_train = train_df["target"].to_numpy()
    x_test = test_df[FEATURES]
    y_test = test_df["target"].to_numpy()
    groups_train = train_df["run_id"].to_numpy()
    cv = GroupKFold(n_splits=3)

    logistic_search = GridSearchCV(
        Pipeline([
            ("scaler", StandardScaler()),
            ("model", LogisticRegression(max_iter=2500, random_state=SEED)),
        ]),
        {"model__C": [0.01, 0.1, 1, 10, 100],
         "model__class_weight": [None, "balanced"]},
        scoring="f1_macro", cv=cv, n_jobs=-1,
    )
    knn_search = GridSearchCV(
        Pipeline([
            ("scaler", StandardScaler()),
            ("model", KNeighborsClassifier()),
        ]),
        {"model__n_neighbors": [3, 5, 9, 15],
         "model__weights": ["uniform", "distance"], "model__p": [1, 2]},
        scoring="f1_macro", cv=cv, n_jobs=-1,
    )
    logistic_search.fit(x_train, y_train, groups=groups_train)
    knn_search.fit(x_train, y_train, groups=groups_train)

    logistic = logistic_search.best_estimator_
    knn = knn_search.best_estimator_
    last_columns = [f"{sensor}__last" for sensor in SENSORS]
    dummy = DummyClassifier(strategy="most_frequent")
    dummy.fit(train_df[last_columns], y_train)

    predictions = {
        "Тривиальная модель": dummy.predict(test_df[last_columns]),
        "Пороговая сигнализация": test_df.apply(threshold_baseline, axis=1).to_numpy(),
        "Логистическая регрессия": logistic.predict(x_test),
        "Метод k ближайших соседей": knn.predict(x_test),
    }

    lead_detail = pd.concat([
        early_warning_rows(test_df, pred, name) for name, pred in predictions.items()
    ], ignore_index=True)
    lead_summary = lead_detail.groupby("model").agg(
        fault_runs=("run_id", "count"),
        detected=("detected", "sum"),
        median_lead_time=("lead_time", "median"),
        mean_lead_time=("lead_time", "mean"),
    ).reset_index()
    lead_summary["detection_rate"] = lead_summary["detected"] / lead_summary["fault_runs"]
    false_alarms = pd.DataFrame([
        false_alarm_row(test_df, pred, name) for name, pred in predictions.items()
    ])
    summary = lead_summary.merge(false_alarms, on="model")

    metrics = {}
    for name, pred in predictions.items():
        row = summary[summary["model"] == name].iloc[0]
        report = classification_report(y_test, pred, digits=6, zero_division=0, output_dict=True)
        metrics[name] = {
            "test_macro_f1": float(f1_score(y_test, pred, average="macro")),
            "fault_runs": int(row["fault_runs"]),
            "detected": int(row["detected"]),
            "median_lead_time": float(row["median_lead_time"]),
            "mean_lead_time": float(row["mean_lead_time"]),
            "detection_rate": float(row["detection_rate"]),
            "normal_runs": int(row["normal_runs"]),
            "run_false_alarm_rate": float(row["run_false_alarm_rate"]),
            "window_false_alarm_rate": float(row["window_false_alarm_rate"]),
            "confusion_matrix": confusion_matrix(y_test, pred, labels=CLASS_NAMES).tolist(),
            "classification_report": clean_report(report),
        }

    test_predictions = test_df[["run_id", "step", "run_class", "fault_start", "accident_step", "target"]].copy()
    for name, pred in predictions.items():
        test_predictions[name] = pred
    test_predictions.to_csv(ASSETS / "test_predictions.csv", index=False)

    joblib.dump(logistic, ASSETS / "model_logistic.joblib")
    joblib.dump(knn, ASSETS / "model_knn.joblib")
    metadata = {
        "dataset": {
            "windows": int(len(df)),
            "features": FEATURES,
            "feature_count": len(FEATURES),
            "sensors": SENSORS,
            "window_length": 30,
            "runs": int(df["run_id"].nunique()),
            "train_runs": sorted(map(int, train_ids)),
            "test_runs": sorted(map(int, test_ids)),
            "train_windows": int(len(train_df)),
            "test_windows": int(len(test_df)),
            "class_names": CLASS_NAMES,
        },
        "selection": {
            "metric": "macro_f1",
            "folds": 3,
            "split_seed": SPLIT_SEED,
            "model_seed": SEED,
            "Логистическая регрессия": {
                "best_cv_macro_f1": float(logistic_search.best_score_),
                "best_params": logistic_search.best_params_,
            },
            "Метод k ближайших соседей": {
                "best_cv_macro_f1": float(knn_search.best_score_),
                "best_params": knn_search.best_params_,
            },
        },
        "metrics": metrics,
    }
    with open(ASSETS / "model_metadata.json", "w", encoding="utf-8") as file:
        json.dump(metadata, file, ensure_ascii=False, indent=2)

    for name, values in metrics.items():
        print(f"{name}: macro F1 = {values['test_macro_f1']:.4f}")
    print("Логистическая регрессия:", logistic_search.best_params_)
    print("Метод k ближайших соседей:", knn_search.best_params_)
    print("Модели и метаданные сохранены в", ASSETS)


if __name__ == "__main__":
    main()
