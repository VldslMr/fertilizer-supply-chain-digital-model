import io

import joblib
import numpy as np
import pandas as pd
import streamlit as st

from src.data import ASSETS_DIR, CLASS_NAMES, FEATURES, SENSOR_INFO, STAT_RU

MODEL_FILES = {
    "Логистическая регрессия": "model_logistic.joblib",
    "Метод k ближайших соседей": "model_knn.joblib",
}


@st.cache_resource(show_spinner=False)
def load_model(model_name):
    return joblib.load(ASSETS_DIR / MODEL_FILES[model_name])


def predict_frame(model_name, frame):
    model = load_model(model_name)
    if model_name == "Метод k ближайших соседей":
        # Явный подсчет голосов сохраняет текстовые классы после загрузки файла.
        scaled = model.named_steps["scaler"].transform(frame[FEATURES])
        classifier = model.named_steps["model"]
        neighbors = classifier.kneighbors(scaled, return_distance=False)
        neighbor_labels = classifier._y[neighbors]
        model_classes = list(classifier.classes_)
        probabilities = np.column_stack([
            (neighbor_labels == index).mean(axis=1) for index in range(len(model_classes))
        ])
        prediction = np.asarray(model_classes)[probabilities.argmax(axis=1)]
    else:
        prediction = model.predict(frame[FEATURES])
        probabilities = model.predict_proba(frame[FEATURES])
        model_classes = list(model.classes_)
    ordered = np.column_stack([
        probabilities[:, model_classes.index(label)] for label in CLASS_NAMES
    ])
    return prediction, ordered


def prediction_table(model_name, frame):
    prediction, probabilities = predict_frame(model_name, frame)
    result = frame[[c for c in ["run_id", "step", "target"] if c in frame.columns]].copy()
    result["Прогноз"] = prediction
    for index, label in enumerate(CLASS_NAMES):
        result[f"Вероятность {label}"] = probabilities[:, index]
    result["Уверенность"] = probabilities.max(axis=1)
    return result


def validate_uploaded_csv(uploaded_file):
    """Проверяет состав признаков и возвращает данные и предупреждения."""
    try:
        raw = uploaded_file.getvalue()
        frame = pd.read_csv(io.BytesIO(raw))
    except Exception as error:
        raise ValueError(f"Не удалось прочитать CSV: {error}") from error
    if frame.empty:
        raise ValueError("Файл не содержит наблюдений.")
    if len(frame) > 20000:
        raise ValueError("За один раз можно проверить не более 20 000 строк.")
    missing = [column for column in FEATURES if column not in frame.columns]
    if missing:
        shown = ", ".join(missing[:6])
        suffix = " и другие" if len(missing) > 6 else ""
        raise ValueError(f"Отсутствуют обязательные столбцы: {shown}{suffix}.")
    features = frame[FEATURES].apply(pd.to_numeric, errors="coerce")
    if features.isna().any().any():
        bad = features.columns[features.isna().any()].tolist()
        raise ValueError(
            "В признаках есть пустые или нечисловые значения. "
            f"Проверьте столбцы: {', '.join(bad[:6])}."
        )
    if not np.isfinite(features.to_numpy(dtype=float)).all():
        raise ValueError("В признаках есть бесконечные значения.")
    result = frame.copy()
    result[FEATURES] = features
    warnings = []
    service_columns = [
        "run_id", "step", "target", "fault_start", "accident_step", "run_class",
    ]
    extra = [column for column in frame.columns if column not in FEATURES + service_columns]
    if extra:
        warnings.append(f"Служебные столбцы не участвуют в прогнозе: {', '.join(extra[:6])}.")
    if "target" in result and not result["target"].isin(CLASS_NAMES).all():
        warnings.append("Столбец target содержит неизвестные классы. Сравнение с фактом не выполняется.")
    return result, warnings


def probability_frame(labels, probabilities):
    values = probabilities[0] if np.asarray(probabilities).ndim == 2 else probabilities
    return pd.DataFrame({"Класс": list(labels), "Вероятность": values})


def logistic_coefficients(class_name):
    model = load_model("Логистическая регрессия")
    classifier = model.named_steps["model"]
    class_index = list(model.classes_).index(class_name)
    coefficients = classifier.coef_[class_index]
    rows = []
    for feature, coefficient in zip(FEATURES, coefficients):
        sensor, stat = feature.split("__")
        sensor_name, unit = SENSOR_INFO[sensor]
        rows.append({
            "Признак": feature,
            "Датчик": sensor_name,
            "Статистика": STAT_RU[stat],
            "Единицы": unit,
            "Коэффициент": float(coefficient),
        })
    result = pd.DataFrame(rows)
    result["Модуль"] = result["Коэффициент"].abs()
    return result.sort_values("Модуль", ascending=False).reset_index(drop=True)
