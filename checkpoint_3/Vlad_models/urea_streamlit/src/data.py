from pathlib import Path
import json

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
ASSETS_DIR = ROOT / "assets"

CLASS_NAMES = ["normal", "catalyst_aging", "heat_loss", "pressure_drop"]
CLASS_RU = {
    "normal": "Норма",
    "catalyst_aging": "Старение катализатора",
    "heat_loss": "Потеря тепла",
    "pressure_drop": "Падение давления",
}
CLASS_SHORT = {
    "normal": "Норма",
    "catalyst_aging": "Катализатор",
    "heat_loss": "Потеря тепла",
    "pressure_drop": "Давление",
}
SENSORS = [
    "T_reformer_out", "T_bed1", "T_bed2", "T_bed3", "Pressure",
    "NH3_outlet_frac", "CH4_slip", "Delta_P", "Burner_load", "CH4_feed",
    "Steam_feed", "Reformer_pressure",
]
STATS = ["last", "mean", "std", "trend"]
FEATURES = [f"{sensor}__{stat}" for sensor in SENSORS for stat in STATS]
SENSOR_INFO = {
    "T_reformer_out": ("Температура на выходе риформера", "К"),
    "T_bed1": ("Температура на выходе слоя 1", "К"),
    "T_bed2": ("Температура на выходе слоя 2", "К"),
    "T_bed3": ("Температура на выходе слоя 3", "К"),
    "Pressure": ("Давление синтеза аммиака", "атм"),
    "NH3_outlet_frac": ("Мольная доля аммиака на выходе", "доля"),
    "CH4_slip": ("Проскок метана", "%"),
    "Delta_P": ("Относительный перепад давления", "условные единицы"),
    "Burner_load": ("Относительная нагрузка горелок", "доля"),
    "CH4_feed": ("Подача метана", "условные единицы"),
    "Steam_feed": ("Подача пара", "условные единицы"),
    "Reformer_pressure": ("Давление риформинга", "атм"),
}
STAT_RU = {
    "last": "Последнее значение",
    "mean": "Среднее",
    "std": "Стандартное отклонение",
    "trend": "Наклон",
}
MODEL_NAMES = [
    "Логистическая регрессия",
    "Метод k ближайших соседей",
    "Пороговая сигнализация",
    "Тривиальная модель",
]


@st.cache_data(show_spinner=False)
def load_window_data():
    return pd.read_csv(DATA_DIR / "urea_ml_dataset.csv")


@st.cache_data(show_spinner=False)
def load_sensor_data():
    return pd.read_csv(DATA_DIR / "urea_sensor_runs.csv")


@st.cache_data(show_spinner=False)
def load_economics_data():
    return pd.read_csv(DATA_DIR / "k_database_hhv.csv")


@st.cache_data(show_spinner=False)
def load_test_predictions():
    return pd.read_csv(ASSETS_DIR / "test_predictions.csv")


@st.cache_data(show_spinner=False)
def load_metadata():
    with open(ASSETS_DIR / "model_metadata.json", encoding="utf-8") as file:
        return json.load(file)


def sensor_label(sensor):
    name, unit = SENSOR_INFO[sensor]
    return f"{name}, {unit}"


def class_label(value, short=False):
    mapping = CLASS_SHORT if short else CLASS_RU
    return mapping.get(value, str(value))


def clean_display_text(value):
    text = str(value)
    for symbol in ["—", "–"]:
        text = text.replace(symbol, ", ")
    return text.replace("-", " ")


def csv_bytes(frame):
    return frame.to_csv(index=False).encode("utf-8-sig")
