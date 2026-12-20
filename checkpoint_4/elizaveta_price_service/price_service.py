"""Модуль Лизы для сервиса: цены Pink Sheet, цена газа по регионам и прогноз цены карбамида.

Главные функции для сервиса:
    load_prices()      - месячные цены 20 рядов Pink Sheet (таблица market_prices)
    get_prices()       - цены выбранных рядов за период (GET /market/prices)
    gas_price()        - цена газа для региона завода (GET /market/gas)
    forecast_price()   - прогноз P10, P50, P90 на 1, 2 и 3 месяца (GET /price/forecast)
    train_and_save()   - обучить модели и сохранить их в artifacts (запускается редко, не на каждый запрос)

Все цены в долларах США. Тонна = метрическая тонна (1000 кг).
Газ в долларах за MMBtu (миллион британских тепловых единиц).
Месяц всегда записан первым числом: 2026-09-01 = сентябрь 2026 года.
"""
from pathlib import Path                               # пути к файлам
import json                                            # чтение и запись параметров моделей
import joblib                                          # сохранение обученных моделей
import numpy as np                                     # числа
import pandas as pd                                    # таблицы
from scipy import stats                                # распределение Стьюдента для p value
from sklearn.pipeline import make_pipeline             # масштабирование и модель в одном объекте
from sklearn.preprocessing import StandardScaler       # приводит признаки к одному масштабу
from sklearn.linear_model import Ridge                 # модель на 1 месяц
from sklearn.ensemble import RandomForestRegressor     # модель на 2 и 3 месяца

HERE = Path(__file__).parent                           # папка модуля
DATA = HERE / "data"                                   # данные
ARTIFACTS = HERE / "artifacts"                         # обученные модели и их параметры

START = "2010-01"                                      # история для обучения начинается с января 2010 года
VAL_START = pd.Timestamp("2018-01-01")                 # первый месяц валидации
TEST_START = pd.Timestamp("2023-10-01")                # первый месяц теста
FEATURES = ["gas_europe", "dap", "coal_aus", "aluminum", "brent", "gas_us", "copper"]  # 7 признаков из EDA

# лучшая модель на каждом горизонте (ноутбук «Чекпоинт 3. Корректировка», раздел 6)
MODELS = {1: ("ridge", 100),            # Ridge с alpha 100
          2: ("random_forest", 10),     # случайный лес, не меньше 10 месяцев в листе
          3: ("random_forest", 10)}

MMBTU_PER_1000M3 = 35.3                 # 1000 кубометров газа примерно равны 35,3 MMBtu
MMBTU_PER_T_COAL = 23.81                # тонна угля 6000 ккал/кг примерно равна 23,81 MMBtu


# ---------------------------------------------------------------- данные

def load_prices(path=DATA / "prices_2009_monthly.csv"):
    """Месячные цены 20 рядов Pink Sheet. Строка = месяц, столбец = ряд."""
    prices = pd.read_csv(path, index_col=0, parse_dates=True)   # первая колонка это дата
    prices.index.name = "month"
    return prices


def get_prices(prices, series, date_from=None, date_to=None):
    """Цены выбранных рядов за период в длинном виде: одна запись = ряд и месяц.
    Ошибка KeyError, если такого ряда нет (на сервере это ответ 404)."""
    missing = [s for s in series if s not in prices.columns]
    if missing:
        raise KeyError(f"нет рядов: {missing}")
    part = prices.loc[date_from:date_to, series]                # нужный период и ряды
    long = part.reset_index().melt(id_vars="month", var_name="series", value_name="value")  # из широкой таблицы в длинную
    long = long.dropna()                                        # пустые месяцы не отдаём
    long["month"] = long["month"].dt.date                       # дата без времени
    return long.to_dict("records")


def load_gas_regions(path=DATA / "gas_regions.csv"):
    """Справочник регионов: откуда брать цену газа (ряд Pink Sheet или фиксированное значение)."""
    return pd.read_csv(path, parse_dates=["valid_from"])


def gas_price(region, prices, month=None, regions=None):
    """Цена газа (для Китая угля) в долларах за MMBtu для региона в указанный месяц.
    По умолчанию берётся последний месяц данных. Ошибка KeyError, если региона нет."""
    regions = load_gas_regions() if regions is None else regions
    month = prices.index[-1] if month is None else pd.Timestamp(month)       # месяц, на который нужна цена
    rows = regions[(regions["region"] == region) & (regions["valid_from"] <= month)]
    if rows.empty:
        raise KeyError(f"нет цены газа для региона {region} на {month.date()}")
    row = rows.sort_values("valid_from").iloc[-1]                           # последнее действующее значение
    if row["kind"] == "series":                                             # цена из ряда Pink Sheet
        value = prices.loc[month, row["series"]]
        if row["series"] == "coal_aus":
            value = value / MMBTU_PER_T_COAL                                 # доллары за тонну угля -> за MMBtu
    else:                                                                   # регулируемая цена, хранится в справочнике
        value = row["usd_per_mmbtu"]
    return {"region": region, "source": row["series"] if row["kind"] == "series" else row["note"],
            "month": month.date(), "usd_per_mmbtu": round(float(value), 3)}


# ---------------------------------------------------------------- модели

def make_model(kind, setting):
    """Создаёт необученную модель по названию и настройке."""
    if kind == "ridge":
        return make_pipeline(StandardScaler(), Ridge(alpha=setting))
    return RandomForestRegressor(n_estimators=200, min_samples_leaf=setting, max_features=0.5, random_state=0)


def make_table(prices, h):
    """Строка = месяц t. Признаки: изменение 7 рядов за месяц t (в долях).
    Ответ y: изменение цены карбамида с месяца t до месяца t + h."""
    table = pd.DataFrame(index=prices.index)
    for col in FEATURES:
        table[col] = prices[col].pct_change()                     # цена в месяц t / цена в месяц t - 1 - 1
    table["y"] = prices["urea"].shift(-h) / prices["urea"] - 1    # будущее изменение цены карбамида
    return table.loc[START:]


def walk_forward(table, h, kind, setting, first, last):
    """Прогноз со скользящим началом: для каждого месяца o модель учится только на прошлом
    (строки до o - h, их ответ уже известен в месяц o) и прогнозирует изменение цены."""
    table = table.dropna(subset=FEATURES)
    origins = table.index[(table.index >= first) & (table.index <= last - pd.DateOffset(months=h))]
    rows = []
    for o in origins:
        known = table.loc[: o - pd.DateOffset(months=h)].dropna()             # только прошлое
        model = make_model(kind, setting).fit(known[FEATURES].values, known["y"].values)
        rows.append({"month": o, "fact": table.loc[o, "y"],
                     "forecast": model.predict(table.loc[[o], FEATURES].values)[0]})
    return pd.DataFrame(rows).set_index("month")


def p_value_vs_constant(res, h):
    """Тест Диболда и Мариано: лучше ли модель константы (цена не изменится) не случайно."""
    d = (res["fact"] - res["forecast"]).values ** 2 - res["fact"].values ** 2   # разница квадратов ошибок
    n, mean = len(d), d.mean()
    acov = [np.mean((d[k:] - mean) * (d[: n - k] - mean)) for k in range(h)]    # поправка на перекрытие ответов
    var = acov[0] + 2 * sum((1 - k / h) * acov[k] for k in range(1, h))
    return float(2 * stats.t.sf(abs(mean / np.sqrt(var / n)), n - 1))


def train_and_save(prices=None, out=ARTIFACTS):
    """Обучает модели на всех известных месяцах, считает квантили ошибок и метрики, сохраняет в out.
    Запускается после обновления цен (POST /price/forecast/run), около 2 минут."""
    prices = load_prices() if prices is None else prices
    out = Path(out)
    out.mkdir(exist_ok=True)
    info = {}
    for h, (kind, setting) in MODELS.items():
        table = make_table(prices, h)

        # квантили ошибок прогноза внутри трейна: из них строятся P10, P50, P90
        inside = walk_forward(table, h, kind, setting, first=pd.Timestamp("2014-01-01"), last=VAL_START)
        q10, q50, q90 = (inside["fact"] - inside["forecast"]).quantile([0.10, 0.50, 0.90])

        # качество на валидации: метрика, p value и доля месяцев, где факт попал между P10 и P90
        val = walk_forward(table, h, kind, setting, first=VAL_START, last=TEST_START)
        metric = np.mean((val["fact"] - val["forecast"]) ** 2) / np.mean(val["fact"] ** 2)
        hit = (val["fact"] >= val["forecast"] + q10) & (val["fact"] <= val["forecast"] + q90)

        # итоговая модель на всех месяцах, где ответ уже известен
        known = table.dropna()
        model = make_model(kind, setting).fit(known[FEATURES].values, known["y"].values)
        joblib.dump(model, out / f"price_h{h}.joblib")

        info[h] = {"model_version": f"{'ridge' if kind == 'ridge' else 'rf'}_h{h}", "model": kind, "setting": setting,
                   "features": FEATURES, "history_start": START, "trained_until": str(known.index[-1].date()),
                   "metric": round(float(metric), 3), "p_value": round(p_value_vs_constant(val, h), 2),
                   "q10": float(q10), "q50": float(q50), "q90": float(q90),
                   "coverage": round(float(hit.mean()), 2), "artifact": f"price_h{h}.joblib"}
    with open(out / "price_models.json", "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=1)
    return info


def forecast_price(prices, as_of=None, horizons=(1, 2, 3), artifacts=ARTIFACTS):
    """Прогноз цены карбамида P10, P50, P90 в долларах за тонну от месяца as_of.
    По умолчанию as_of = последний месяц данных. Модели и квантили берутся из artifacts.
    Ошибка ValueError: горизонт вне 1, 2, 3 (на сервере 422) или нет цен за as_of и прошлый месяц (400)."""
    as_of = prices.index[-1] if as_of is None else pd.Timestamp(as_of)
    if any(h not in MODELS for h in horizons):
        raise ValueError("горизонт может быть только 1, 2 или 3 месяца")
    if as_of not in prices.index or as_of - pd.DateOffset(months=1) not in prices.index:
        raise ValueError(f"нет цен за {as_of.date()} или за предыдущий месяц")
    with open(Path(artifacts) / "price_models.json", encoding="utf-8") as f:
        info = json.load(f)
    x = prices[FEATURES].pct_change().loc[[as_of]].values             # изменение 7 рядов за последний месяц
    price_now = float(prices.loc[as_of, "urea"])                      # цена карбамида в месяц as_of
    result = []
    for h in horizons:
        meta = info[str(h)]
        model = joblib.load(Path(artifacts) / meta["artifact"])
        change = float(model.predict(x)[0])                           # прогноз изменения цены через h месяцев
        result.append({"as_of": as_of.date(), "target_month": (as_of + pd.DateOffset(months=h)).date(), "horizon": h,
                       "p10": round(price_now * (1 + change + meta["q10"]), 1),
                       "p50": round(price_now * (1 + change + meta["q50"]), 1),
                       "p90": round(price_now * (1 + change + meta["q90"]), 1),
                       "model_version": meta["model_version"]})
    return result


if __name__ == "__main__":
    print(train_and_save())                                           # обучить и сохранить модели
    print(forecast_price(load_prices()))                              # прогноз от последнего месяца
