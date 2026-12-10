"""Общий код для ноутбука 03_models: таблица признаков, подбор настроек на трейне,
прогноз со скользящим началом на валидации и метрика «ошибка модели / ошибка константы».

Цель: на сколько процентов изменится цена карбамида через h месяцев.
Константа (наивный прогноз): цена останется такой же, то есть изменение равно нулю.
"""
import numpy as np                                    # числа и массивы
import pandas as pd                                   # таблицы
from scipy import stats                               # распределение Стьюдента для теста
from sklearn.linear_model import LinearRegression, Ridge, Lasso
from sklearn.neighbors import KNeighborsRegressor, KNeighborsClassifier
from sklearn.preprocessing import StandardScaler      # приводит признаки к одному масштабу
from sklearn.pipeline import make_pipeline            # склеивает масштабирование и модель
from sklearn.model_selection import TimeSeriesSplit   # деление трейна по времени для подбора настроек

START = "2010-01"                        # все модели учатся на истории с января 2010 года
VAL_START = pd.Timestamp("2018-01-01")    # первый месяц валидации; всё раньше является трейном
TEST_START = pd.Timestamp("2023-10-01")   # с этого месяца тест, его не трогаем до конца проекта
SEVEN = ["gas_europe", "dap", "coal_aus", "aluminum", "brent", "gas_us", "copper"]  # 7 признаков из EDA


def make_table(prices, h, extra=None):
    """Строка = месяц t. Признаки: изменение цены каждого товара за месяц t (в долях).
    Ответ y: изменение цены карбамида с месяца t до месяца t + h."""
    table = pd.DataFrame(index=prices.index)
    for col in SEVEN:
        table[col] = prices[col].pct_change()                 # (цена_t / цена_{t-1}) - 1
    if extra is not None:
        table = table.join(extra)                              # новые признаки ребят, если есть
    table["y"] = prices["urea"].shift(-h) / prices["urea"] - 1  # будущее изменение цены карбамида
    return table


def model_list():
    """Модели и сетки настроек. Масштабирование стоит внутри модели,
    поэтому оно каждый раз обучается только на тех данных, на которых учится модель."""
    return {
        "Линейная регрессия": (lambda p: make_pipeline(StandardScaler(), LinearRegression()), [None]),
        "Ridge": (lambda a: make_pipeline(StandardScaler(), Ridge(alpha=a)), [0.1, 1, 3, 10, 30, 100, 300, 1000, 3000, 10000]),
        "Lasso": (lambda a: make_pipeline(StandardScaler(), Lasso(alpha=a, max_iter=50000)),
                  [0.0001, 0.0003, 0.001, 0.002, 0.005, 0.01, 0.03]),
        "kNN регрессия": (lambda k: make_pipeline(StandardScaler(), KNeighborsRegressor(n_neighbors=k)),
                          [3, 5, 10, 15, 20, 30, 40]),
    }


def tune(make, grid, train, h, cols, gap_rows=None):
    """Подбор настройки только на трейне: трейн делим по времени на 5 частей,
    учимся на ранних, проверяем на следующей, берём настройку с наименьшей средней ошибкой."""
    if grid == [None]:
        return None                                          # у обычной регрессии настраивать нечего
    X, y = train[cols].values, train["y"].values
    cv = TimeSeriesSplit(n_splits=5, gap=gap_rows if gap_rows is not None else h - 1)  # зазор убирает перекрытие ответов
    best_param, best_err = None, np.inf
    for p in grid:
        errors = []
        for fit_idx, check_idx in cv.split(X):
            try:
                m = make(p).fit(X[fit_idx], y[fit_idx])
                errors.append(np.mean((m.predict(X[check_idx]) - y[check_idx]) ** 2))
            except ValueError:                               # например, у kNN соседей больше, чем строк в обучении
                errors.append(np.inf)
        if np.mean(errors) < best_err:
            best_param, best_err = p, np.mean(errors)
    return best_param


def walk_forward(table, h, make, param, start, cols, first=VAL_START, last=TEST_START):
    """Прогноз со скользящим началом. Для каждого месяца валидации o модель учится
    на строках до o - h (их ответ уже известен в месяц o) и прогнозирует изменение цены."""
    table = table.loc[start:].dropna(subset=cols)
    origins = table.index[(table.index >= first) & (table.index <= last - pd.DateOffset(months=h))]
    rows = []
    for o in origins:
        known = table.loc[: o - pd.DateOffset(months=h)].dropna()       # только прошлое
        model = make(param).fit(known[cols].values, known["y"].values)
        forecast = model.predict(table.loc[[o], cols].values)[0]
        rows.append({"date": o, "fact": table.loc[o, "y"], "forecast": forecast})
    return pd.DataFrame(rows).set_index("date")


def run(prices, h, start, make, grid, extra=None):
    """Полный цикл: таблица, подбор настройки на трейне, прогноз на валидации."""
    table = make_table(prices, h, extra)
    cols = [c for c in table.columns if c != "y"]
    train = table.loc[start: VAL_START - pd.DateOffset(months=h)].dropna(subset=cols + ["y"])
    param = tune(make, grid, train, h, cols)
    return param, walk_forward(table, h, make, param, start, cols)


def ratio(res):
    """Ключевая метрика: средний квадрат ошибки модели / средний квадрат ошибки константы.
    Константа прогнозирует изменение 0, поэтому её ошибка равна самому факту."""
    return np.mean((res["fact"] - res["forecast"]) ** 2) / np.mean(res["fact"] ** 2)


def dm_pvalue(err_a, err_b, h):
    """Тест Диболда и Мариано: случайна ли разница квадратов ошибок двух прогнозов.
    Учитывает, что при h = 3 соседние ошибки перекрываются (поправка Ньюи и Уэста)."""
    d = np.asarray(err_a) ** 2 - np.asarray(err_b) ** 2
    n, mean = len(d), d.mean()
    acov = [np.mean((d[k:] - mean) * (d[: n - k] - mean)) for k in range(h)]
    var = acov[0] + 2 * sum((1 - k / h) * acov[k] for k in range(1, h))
    t = mean / np.sqrt(var / n)
    return 2 * stats.t.sf(abs(t), n - 1)


def vs_naive_p(res, h):
    """p-value: лучше ли модель константы не случайно."""
    return dm_pvalue(res["fact"] - res["forecast"], res["fact"], h)


def check_new_features(prices, extra, h, start=START):
    """Для ребят: даёт ли новый признак выигрыш. extra: таблица, у которой индекс равен дате (первое число месяца),
    и колонками признаков, которые известны рынку в этом месяце.
    Если ряд начинается позже 2010 года, месяцы до его начала заполняются нулём. Сравниваем Ridge на 7 признаках
    и Ridge на 7 признаках + новые, обе с настройкой, подобранной на трейне."""
    make, grid = model_list()["Ridge"]
    _, base = run(prices, h, start, make, grid)
    _, new = run(prices, h, start, make, grid, extra=extra)
    base = base.loc[new.index]                               # одинаковые месяцы для честного сравнения
    return pd.Series({
        "метрика без признака": round(ratio(base), 3),
        "метрика с признаком": round(ratio(new), 3),
        "p value разницы": round(dm_pvalue(new["fact"] - new["forecast"], base["fact"] - base["forecast"], h), 2),
        "месяцев валидации": len(new),
    })
