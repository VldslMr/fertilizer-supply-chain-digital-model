import html

import numpy as np
import pandas as pd
import streamlit as st
from sklearn.metrics import f1_score

from src.charts import (
    coefficient_chart, confusion_chart, cost_comparison, model_score_chart,
    probability_chart, run_trajectory, window_class_chart,
)
from src.data import (
    CLASS_NAMES, CLASS_RU, CLASS_SHORT, FEATURES, MODEL_NAMES, SENSORS,
    SENSOR_INFO, STAT_RU, class_label, clean_display_text, csv_bytes,
    load_economics_data, load_metadata, load_sensor_data,
    load_test_predictions, load_window_data, sensor_label,
)
from src.economics import export_scenario, gas_table, scenario_table
from src.modeling import (
    logistic_coefficients, predict_frame, prediction_table, validate_uploaded_csv,
)
from src.ui import (
    app_footer, metric_row, note, page_header, section_heading,
)


def decimal(value, digits=2):
    return f"{value:.{digits}f}".replace(".", ",")


def integer(value):
    return f"{int(round(value)):,}".replace(",", " ")


def render_overview():
    page_header(
        "01", "Система проекта", "От физики процесса к раннему сигналу",
        "Единая цепочка связывает расчет производства, стоимость газа и распознавание "
        "развивающихся сбоев по окну показаний датчиков.",
    )
    metadata = load_metadata()
    logistic = metadata["metrics"]["Логистическая регрессия"]
    metric_row([
        ("Сырых показаний", "8 550", "100 прогонов по 12 датчикам"),
        ("Окон для обучения", "5 000", "Каждое окно содержит 30 шагов"),
        ("Macro F1", decimal(logistic["test_macro_f1"], 4), "25 отложенных прогонов", True),
        ("Упреждение", "26,5 шага", "Медиана для логистической регрессии"),
    ])

    section_heading(
        "01.1", "Сквозная физическая модель",
        "Расчет начинается с метана и пара. Для подробной проверки выбрана колонна синтеза аммиака.",
    )
    stages = [
        ("01", "Паровой риформинг", "Кинетика Xu и Froment"),
        ("02", "Котел утилизатор", "Тепловой и материальный баланс"),
        ("03", "Конверсия CO", "Последовательные стадии"),
        ("04", "Синтез аммиака", "Три слоя и два байпаса"),
        ("05", "Синтез карбамида", "Итоговый выпуск продукта"),
    ]
    parts = []
    for index, (number, name, detail) in enumerate(stages):
        selected = " selected" if number == "04" else ""
        parts.append(f"""<div class="process-stage{selected}">
            <div class="process-number">{number}</div>
            <div class="process-name">{name}</div>
            <div class="process-detail">{detail}</div>
        </div>""")
        if index < len(stages) - 1:
            parts.append('<div class="process-arrow">→</div>')
    st.markdown(f'<div class="process">{"".join(parts)}</div>', unsafe_allow_html=True)

    left, right = st.columns([1.05, 0.95], gap="large")
    with left:
        section_heading("01.2", "Две прикладные задачи")
        st.markdown("""
        <ul class="plain-list">
            <li><strong>Экономика.</strong> Оценить, как удельный расход энергии и цена TTF изменяют газовую составляющую себестоимости тонны карбамида.</li>
            <li><strong>Диагностика.</strong> Отличать норму от старения катализатора, потери тепла и падения давления до достижения аварийного порога.</li>
            <li><strong>Сравнение.</strong> Проверять обучаемые модели против тривиального решения и ретроспективной пороговой сигнализации.</li>
        </ul>
        """, unsafe_allow_html=True)
    with right:
        section_heading("01.3", "Как устроены наблюдения")
        st.markdown("""
        <ul class="plain-list">
            <li>Каждый прогон относится к одному из четырех режимов.</li>
            <li>Физические значения дополнены процессным шумом и шумом измерения.</li>
            <li>Из каждых 30 последовательных шагов вычисляются последнее значение, среднее, стандартное отклонение и наклон.</li>
            <li>Обучающая и проверочная части разделены по целым прогонам.</li>
        </ul>
        """, unsafe_allow_html=True)

    note(
        "<strong>Граница результата.</strong> Приложение демонстрирует методику на синтетических данных. "
        "Оно не подключено к заводу и не заменяет промышленную систему безопасности.",
        "copper",
    )
    app_footer()


def render_economics():
    page_header(
        "02", "Экономический расчет", "Цена газа в себестоимости тонны",
        "Сравнение технологий на единой базе высшей теплоты сгорания. Цена TTF задается "
        "пользователем как сценарное допущение, а не загружается как текущая котировка.",
    )
    economics = load_economics_data()
    gas = gas_table(economics)
    for column in ["Источник", "Технология"]:
        gas[column] = gas[column].map(clean_display_text)
    economics = economics.copy()
    economics["Тип завода / Технология"] = economics["Тип завода / Технология"].map(clean_display_text)
    economics["Источник"] = economics["Источник"].map(clean_display_text)

    section_heading("02.1", "Исходные допущения", "Все три параметра участвуют в расчете.")
    technology_col, price_col, output_col = st.columns([1.5, 0.8, 0.8], gap="large")
    with technology_col:
        technology = st.selectbox("Газовая технология", gas["Технология"].tolist())
    with price_col:
        gas_price = st.slider("Цена TTF, долларов за MMBtu", 1.0, 60.0, 12.0, 0.5)
    with output_col:
        annual_output = st.number_input(
            "Годовой выпуск, тонн", min_value=100000, max_value=3000000,
            value=1000000, step=50000,
        )

    scenarios = scenario_table(economics, gas_price, annual_output)
    selected = scenarios[scenarios["Технология"] == technology].iloc[0]
    best = scenarios.iloc[0]
    difference = selected["Стоимость газа, долларов за тонну"] - best["Стоимость газа, долларов за тонну"]
    metric_row([
        ("Газ на тонну", f"{decimal(selected['Стоимость газа, долларов за тонну'])} $", "Только газовая составляющая", True),
        ("Затраты за год", f"{decimal(selected['Годовые затраты, млн долларов'], 1)} млн $", f"При выпуске {integer(annual_output)} тонн"),
        ("Удельный расход", decimal(selected["Расход на карбамид"]), "MMBtu на тонну карбамида, HHV"),
        ("Разница с лучшим", f"{decimal(difference)} $", f"Лучший вариант: {best['Технология']}"),
    ])
    st.markdown(
        '<div class="formula">Стоимость газа на тонну = удельный расход энергии × цена TTF</div>',
        unsafe_allow_html=True,
    )

    left, right = st.columns([1.35, 0.65], gap="large")
    with left:
        section_heading("02.2", "Сравнение газовых маршрутов")
        st.plotly_chart(cost_comparison(scenarios, technology), width="stretch", config={"displaylogo": False})
    with right:
        section_heading("02.3", "Выбранный сценарий")
        st.markdown(f"""
        <ul class="plain-list">
            <li><strong>{html.escape(technology)}</strong></li>
            <li>Источник: {html.escape(selected['Источник'])}</li>
            <li>Годовой расход энергии: {decimal(selected['Годовой расход энергии, млн MMBtu'], 2)} млн MMBtu</li>
            <li>База пересчета: {html.escape(str(selected['База']))}</li>
        </ul>
        """, unsafe_allow_html=True)
        st.download_button(
            "Выгрузить выбранный сценарий",
            data=csv_bytes(export_scenario(selected, gas_price, annual_output)),
            file_name="сценарий_стоимости_газа.csv",
            mime="text/csv",
            width="stretch",
        )

    section_heading("02.4", "Вся сравнительная таблица")
    display = scenarios[[
        "Технология", "Источник", "Расход на карбамид",
        "Стоимость газа, долларов за тонну", "Годовые затраты, млн долларов",
    ]].copy()
    display.columns = ["Технология", "Источник", "MMBtu на тонну", "Долларов на тонну", "Млн долларов за год"]
    st.dataframe(
        display.round(2), width="stretch", hide_index=True,
        column_config={
            "Долларов на тонну": st.column_config.NumberColumn(format="%.2f"),
            "Млн долларов за год": st.column_config.NumberColumn(format="%.2f"),
        },
    )
    coal = economics[economics["Маршрут"] == "coal"].iloc[0]
    note(
        f"<strong>Угольный маршрут показан отдельно.</strong> Для угольной газификации BAT "
        f"энергетический эквивалент составляет {decimal(coal['k_MMBtu_т_карбамида_HHV'])} MMBtu "
        "на тонну карбамида. Это не расход природного газа, поэтому цена TTF к этой строке не применяется. "
        "В расчет также не входят электроэнергия, аммиачный и углекислотный баланс, амортизация и прочие затраты.",
        "copper",
    )
    app_footer()


def render_data():
    page_header(
        "03", "Набор данных", "Что видит модель",
        "Исходные траектории, оконные признаки и фактические режимы доступны для исследования "
        "и выгрузки. Служебные поля не входят в число признаков.",
    )
    sensor_data = load_sensor_data()
    windows = load_window_data()
    metric_row([
        ("Прогонов", "100", "По 25 прогонов каждого режима"),
        ("Датчиков", "12", "Непрерывные показания с шумом"),
        ("Окон", "5 000", "Длина каждого окна равна 30 шагам"),
        ("Признаков", "48", "Четыре статистики для каждого датчика", True),
    ])
    run_tab, window_tab, feature_tab = st.tabs(["Траектория прогона", "Набор окон", "Состав признаков"])

    with run_tab:
        section_heading("03.1", "Исходные показания", "Медная линия отмечает начало сбоя, темная линия отмечает аварийный порог.")
        class_col, run_col, scale_col = st.columns([1.1, 0.65, 0.85], gap="large")
        with class_col:
            run_class = st.selectbox(
                "Режим прогона", CLASS_NAMES, format_func=lambda value: CLASS_RU[value], key="data_run_class",
            )
        available_runs = sorted(sensor_data.loc[sensor_data["fault_type"] == run_class, "run_id"].unique())
        with run_col:
            run_id = st.selectbox("Номер прогона", available_runs, key="data_run_id")
        with scale_col:
            normalize = st.checkbox("Нормировать датчики", value=True)
        sensors = st.multiselect(
            "Датчики на графике", SENSORS,
            default=["T_reformer_out", "NH3_outlet_frac", "Pressure"],
            format_func=sensor_label, max_selections=5,
        )
        run = sensor_data[sensor_data["run_id"] == run_id].copy()
        run_windows = windows[windows["run_id"] == run_id]
        fault_start = run["fault_start"].dropna()
        accident = run["accident_step"].dropna()
        metric_row([
            ("Длина прогона", f"{len(run)} шагов", f"Номер прогона {run_id}"),
            ("Начало сбоя", integer(fault_start.iloc[0]) if len(fault_start) else "Нет", CLASS_RU[run_class]),
            ("Аварийный порог", integer(accident.iloc[0]) if len(accident) else "Не достигнут", "По правилу цифрового двойника"),
            ("Окон в наборе", integer(len(run_windows)), "После обязательного и случайного отбора"),
        ])
        if sensors:
            st.plotly_chart(
                run_trajectory(run, sensors, normalize=normalize), width="stretch",
                config={"displaylogo": False},
            )
            if normalize:
                st.caption("Для каждого датчика вычтено среднее прогона, результат делен на его стандартное отклонение.")
        else:
            st.info("Выберите хотя бы один датчик.")
        export = run[["run_id", "step"] + SENSORS + ["fault_type", "fault_start", "accident_step"]]
        st.download_button(
            "Выгрузить этот прогон", csv_bytes(export), f"прогон_{run_id}.csv", "text/csv",
        )

    with window_tab:
        section_heading("03.2", "Оконные наблюдения", "Фильтры действуют на таблицу, график и выгружаемый файл.")
        classes_col, runs_col, steps_col = st.columns([1.1, 0.9, 0.9], gap="large")
        with classes_col:
            selected_classes = st.multiselect(
                "Фактические классы", CLASS_NAMES, default=CLASS_NAMES,
                format_func=lambda value: CLASS_RU[value],
            )
        with runs_col:
            run_range = st.slider("Диапазон номеров прогонов", 0, 99, (0, 99))
        with steps_col:
            step_range = st.slider("Последний шаг окна", 29, 124, (29, 124))
        filtered = windows[
            windows["target"].isin(selected_classes)
            & windows["run_id"].between(*run_range)
            & windows["step"].between(*step_range)
        ]
        chart_col, description_col = st.columns([1.25, 0.75], gap="large")
        with chart_col:
            st.plotly_chart(window_class_chart(filtered), width="stretch", config={"displaylogo": False})
        with description_col:
            st.markdown(f"""
            <ul class="plain-list">
                <li>Отобрано <strong>{integer(len(filtered))}</strong> окон.</li>
                <li>Представлено <strong>{filtered['run_id'].nunique()}</strong> прогонов.</li>
                <li>В каждой строке 48 признаков и фактический класс.</li>
                <li>Поля начала сбоя и аварийного порога нужны только для анализа.</li>
            </ul>
            """, unsafe_allow_html=True)
        display = filtered.copy()
        display["target"] = display["target"].map(CLASS_RU)
        display = display.rename(columns={
            "run_id": "Прогон", "step": "Последний шаг", "run_class": "Режим прогона",
            "fault_start": "Начало сбоя", "accident_step": "Аварийный порог", "target": "Класс",
        })
        if len(display) > 500:
            st.caption(f"В таблице показаны первые 500 строк из {integer(len(display))}. Выгружаются все отобранные строки.")
        st.dataframe(display.head(500), width="stretch", hide_index=True, height=390)
        st.download_button(
            "Выгрузить отобранные окна", csv_bytes(filtered), "отобранные_окна.csv", "text/csv",
            disabled=filtered.empty,
        )

    with feature_tab:
        section_heading("03.3", "Четыре статистики на датчик", "Порядок столбцов сохраняется при обучении и прогнозировании.")
        rows = []
        for sensor in SENSORS:
            name, unit = SENSOR_INFO[sensor]
            for stat in ["last", "mean", "std", "trend"]:
                rows.append({
                    "Столбец": f"{sensor}__{stat}", "Датчик": name,
                    "Статистика": STAT_RU[stat], "Единицы": unit,
                })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, height=520)
        st.markdown("""
        <ul class="plain-list">
            <li><strong>Последнее значение</strong> описывает состояние на конечном шаге окна.</li>
            <li><strong>Среднее</strong> описывает уровень показания за 30 шагов.</li>
            <li><strong>Стандартное отклонение</strong> измеряет изменчивость внутри окна.</li>
            <li><strong>Наклон</strong> равен коэффициенту линейной зависимости показания от номера шага.</li>
        </ul>
        """, unsafe_allow_html=True)
    app_footer()


def render_models():
    page_header(
        "04", "Проверка качества", "Сравнение на отложенных прогонах",
        "Параметры выбраны только на обучающей части. Проверка выполнена на 25 целых прогонах, "
        "которые не участвовали в подборе параметров.",
    )
    metadata = load_metadata()
    metrics = metadata["metrics"]
    selection = metadata["selection"]
    logistic = metrics["Логистическая регрессия"]
    metric_row([
        ("Проверочных прогонов", "25", f"{integer(metadata['dataset']['test_windows'])} окон"),
        ("Macro F1", decimal(logistic["test_macro_f1"], 4), "Логистическая регрессия", True),
        ("Обнаружено сбоев", f"{logistic['detected']} из {logistic['fault_runs']}", "Правильный класс после начала сбоя"),
        ("Ложные тревоги", "4 из 7", "Нормальные прогоны хотя бы с одной тревогой"),
    ])

    left, right = st.columns([1.15, 0.85], gap="large")
    with left:
        section_heading("04.1", "Основная метрика")
        st.plotly_chart(model_score_chart(metrics), width="stretch", config={"displaylogo": False})
    with right:
        section_heading("04.2", "Раннее обнаружение")
        st.markdown("""
        <ul class="plain-list">
            <li><strong>Логистическая регрессия.</strong> 18 сбоев из 18, медианное упреждение 26,5 шага.</li>
            <li><strong>Метод соседей.</strong> 18 сбоев из 18, медианное упреждение 22 шага.</li>
            <li><strong>Пороговая сигнализация.</strong> 18 сбоев из 18, медианное упреждение 2 шага.</li>
            <li>Упреждение измеряется от первого правильного сигнала до аварийного порога.</li>
        </ul>
        """, unsafe_allow_html=True)

    section_heading("04.3", "Полная таблица проверки")
    rows = []
    for name in MODEL_NAMES:
        values = metrics[name]
        false_count = int(round(values["run_false_alarm_rate"] * values["normal_runs"]))
        rows.append({
            "Модель": name,
            "Macro F1": values["test_macro_f1"],
            "Обнаружено": f"{values['detected']} из {values['fault_runs']}",
            "Упреждение, шаги": values["median_lead_time"],
            "Ложные тревоги": f"{false_count} из {values['normal_runs']}",
            "Доля окон с тревогой в норме": values["window_false_alarm_rate"],
        })
    st.dataframe(
        pd.DataFrame(rows), width="stretch", hide_index=True,
        column_config={
            "Macro F1": st.column_config.NumberColumn(format="%.4f"),
            "Упреждение, шаги": st.column_config.NumberColumn(format="%.1f"),
            "Доля окон с тревогой в норме": st.column_config.ProgressColumn(
                min_value=0.0, max_value=1.0, format="percent",
            ),
        },
    )

    section_heading("04.4", "Ошибки по классам")
    model_name = st.selectbox("Модель для подробного разбора", MODEL_NAMES[:2])
    values = metrics[model_name]
    matrix_col, report_col = st.columns([0.95, 1.05], gap="large")
    with matrix_col:
        st.plotly_chart(confusion_chart(values["confusion_matrix"]), width="stretch", config={"displaylogo": False})
    with report_col:
        report_rows = []
        for label in CLASS_NAMES:
            report = values["classification_report"][label]
            report_rows.append({
                "Класс": CLASS_RU[label], "Точность": report["precision"],
                "Полнота": report["recall"], "F1": report["f1-score"],
                "Окон": report["support"],
            })
        st.dataframe(
            pd.DataFrame(report_rows), width="stretch", hide_index=True,
            column_config={
                "Точность": st.column_config.NumberColumn(format="%.3f"),
                "Полнота": st.column_config.NumberColumn(format="%.3f"),
                "F1": st.column_config.NumberColumn(format="%.3f"),
            },
        )
        st.caption("Точность и полнота вычислены отдельно для каждого класса. Macro F1 равно среднему четырех значений F1 без взвешивания.")

    section_heading("04.5", "Почему выбраны такие параметры")
    logistic_expander = st.expander("Логистическая регрессия: C = 0,1, без взвешивания классов", expanded=True)
    with logistic_expander:
        st.markdown("""
        <ul class="plain-list">
            <li><strong>C</strong> управляет силой регуляризации. Меньшее значение сильнее ограничивает коэффициенты и снижает риск подгонки под шум.</li>
            <li>Проверялись значения 0,01; 0,1; 1; 10; 100. Значение 0,1 дало наилучшую среднюю проверку внутри обучающей части.</li>
            <li>Взвешивание классов проверялось отдельно. Оно не улучшило Macro F1, поэтому итоговая модель использует равные исходные веса наблюдений.</li>
        </ul>
        """, unsafe_allow_html=True)
        st.caption(f"Лучшая внутренняя проверка: Macro F1 = {decimal(selection['Логистическая регрессия']['best_cv_macro_f1'], 4)}.")
    knn_expander = st.expander("Метод k ближайших соседей: 15 соседей, равные веса, манхэттенское расстояние")
    with knn_expander:
        st.markdown("""
        <ul class="plain-list">
            <li><strong>15 соседей</strong> уменьшают чувствительность к отдельным шумным окнам без чрезмерного сглаживания границ классов.</li>
            <li><strong>Равные веса</strong> оказались лучше весов, обратных расстоянию.</li>
            <li><strong>Манхэттенское расстояние</strong> суммирует модули различий по признакам. На этой задаче оно оказалось лучше евклидова расстояния.</li>
        </ul>
        """, unsafe_allow_html=True)
        st.caption(f"Лучшая внутренняя проверка: Macro F1 = {decimal(selection['Метод k ближайших соседей']['best_cv_macro_f1'], 4)}.")
    note(
        "Внутри каждой модели признаки масштабируются. Подбор выполнялся групповой перекрестной проверкой "
        "с тремя частями: окна одного прогона не попадали одновременно в обучение и внутреннюю проверку."
    )

    if model_name == "Логистическая регрессия":
        section_heading("04.6", "Какие признаки влияют на линейное решение")
        coefficient_class = st.selectbox(
            "Класс для анализа коэффициентов", CLASS_NAMES,
            format_func=lambda value: CLASS_RU[value],
        )
        coefficients = logistic_coefficients(coefficient_class)
        st.plotly_chart(coefficient_chart(coefficients), width="stretch", config={"displaylogo": False})
        st.caption("Показаны 14 наибольших коэффициентов по модулю после масштабирования. Это связь внутри синтетической модели, а не доказательство физической причины.")
    note(
        "<strong>Ограничение проверки.</strong> Нормальные прогоны стабильнее многих реальных режимов, "
        "а потеря тепла частично видна через нагрузку горелок. Поэтому переносить метрики и важность "
        "датчиков на завод без новой проверки нельзя.",
        "copper",
    )
    app_footer()


def render_signal():
    page_header(
        "05", "Применение модели", "Проверка сигнала по окну",
        "Выберите готовое окно или загрузите свой CSV с 48 признаками. Приложение применит "
        "сохраненную модель и покажет вероятности всех режимов.",
    )
    windows = load_window_data()
    sensors = load_sensor_data()
    metadata = load_metadata()
    model_col, space_col = st.columns([1.1, 1.9], gap="large")
    with model_col:
        model_name = st.selectbox("Модель прогнозирования", MODEL_NAMES[:2], key="signal_model")
    project_tab, upload_tab = st.tabs(["Окно из проекта", "Пакетная проверка CSV"])

    with project_tab:
        section_heading("05.1", "Выбор наблюдения", "По умолчанию доступны только прогоны из отложенной проверки.")
        test_only = st.checkbox("Только проверочные прогоны", value=True)
        allowed_runs = set(metadata["dataset"]["test_runs"]) if test_only else set(windows["run_id"].unique())
        available = windows[windows["run_id"].isin(allowed_runs)]
        run_col, step_col, sensor_col = st.columns([0.75, 1.15, 1.1], gap="large")
        run_options = sorted(available["run_id"].unique())
        default_run = 27 if 27 in run_options else run_options[0]
        with run_col:
            run_id = st.selectbox(
                "Номер прогона", run_options, index=run_options.index(default_run), key="signal_run",
            )
        run_windows = available[available["run_id"] == run_id].sort_values("step")
        with step_col:
            step = st.select_slider(
                "Последний шаг окна", options=run_windows["step"].tolist(),
                value=run_windows["step"].iloc[-1],
            )
        with sensor_col:
            sensor = st.selectbox(
                "Датчик для траектории", SENSORS, index=SENSORS.index("NH3_outlet_frac"),
                format_func=sensor_label, key="signal_sensor",
            )
        row = run_windows[run_windows["step"] == step].iloc[[0]]
        prediction, probabilities = predict_frame(model_name, row)
        predicted = prediction[0]
        probability = probabilities[0]
        confidence = float(probability.max())
        actual = row["target"].iloc[0]
        correct = predicted == actual
        accident = row["accident_step"].iloc[0]
        if pd.notna(accident):
            remaining = int(accident - step)
            remaining_text = f"{remaining} шагов" if remaining >= 0 else "Порог пройден"
        else:
            remaining_text = "Не применимо"
        truth_class = "truth-ok" if correct else "truth-bad"
        truth_text = "Совпадает с фактом" if correct else "Не совпадает с фактом"
        st.markdown(f"""
        <div class="prediction">
            <div>
                <div class="prediction-label">Прогноз модели</div>
                <div class="prediction-value">{html.escape(CLASS_RU[predicted])}</div>
                <div class="prediction-meta">Факт: {html.escape(CLASS_RU[actual])} · <span class="{truth_class}">{truth_text}</span></div>
            </div>
            <div>
                <div class="prediction-label">Наибольшая вероятность</div>
                <div class="prediction-score">{decimal(confidence * 100, 1)}%</div>
                <div class="prediction-meta">До аварийного порога: {remaining_text}</div>
            </div>
        </div>
        """, unsafe_allow_html=True)

        probability_col, facts_col = st.columns([1.1, 0.9], gap="large")
        with probability_col:
            st.plotly_chart(
                probability_chart(probability, predicted), width="stretch",
                config={"displaylogo": False},
            )
        with facts_col:
            feature_prefix = f"{sensor}__"
            st.markdown(f"""
            <ul class="plain-list">
                <li><strong>{html.escape(SENSOR_INFO[sensor][0])}</strong></li>
                <li>Последнее значение: {decimal(row[f'{feature_prefix}last'].iloc[0], 4)} {SENSOR_INFO[sensor][1]}</li>
                <li>Среднее за окно: {decimal(row[f'{feature_prefix}mean'].iloc[0], 4)} {SENSOR_INFO[sensor][1]}</li>
                <li>Стандартное отклонение: {decimal(row[f'{feature_prefix}std'].iloc[0], 4)}</li>
                <li>Наклон за шаг: {decimal(row[f'{feature_prefix}trend'].iloc[0], 5)}</li>
            </ul>
            """, unsafe_allow_html=True)
        run = sensors[sensors["run_id"] == run_id]
        st.plotly_chart(
            run_trajectory(run, [sensor], normalize=False, window=(step - 29, step)),
            width="stretch", config={"displaylogo": False},
        )
        st.caption("Медная область показывает 30 шагов, из которых вычислены признаки текущего окна.")

    with upload_tab:
        section_heading("05.2", "Свой набор окон", "Модель не переобучается. Загруженные строки только масштабируются и классифицируются.")
        sample = windows[windows["run_id"].isin(metadata["dataset"]["test_runs"])].head(20)
        st.download_button(
            "Скачать пример CSV с 48 признаками", csv_bytes(sample), "пример_окон.csv", "text/csv",
        )
        st.markdown("""
        <ul class="plain-list">
            <li>Обязательны 48 столбцов с именами из набора проекта.</li>
            <li>Столбцы run_id, step и target необязательны и нужны только для идентификации и сравнения.</li>
            <li>Пустые, нечисловые и бесконечные значения признаков не принимаются.</li>
        </ul>
        """, unsafe_allow_html=True)
        uploaded = st.file_uploader("CSV с оконными признаками", type=["csv"])
        if uploaded is not None:
            try:
                uploaded_frame, warnings = validate_uploaded_csv(uploaded)
            except ValueError as error:
                st.error(str(error))
            else:
                for warning in warnings:
                    st.warning(warning)
                predictions = prediction_table(model_name, uploaded_frame)
                output = uploaded_frame.copy()
                output["prediction"] = predictions["Прогноз"]
                for label in CLASS_NAMES:
                    output[f"probability_{label}"] = predictions[f"Вероятность {label}"]
                output["confidence"] = predictions["Уверенность"]
                metric_row([
                    ("Строк проверено", integer(len(output)), "Все строки получили прогноз"),
                    ("Модель", "Логистическая" if model_name == MODEL_NAMES[0] else "Метод соседей", "Готовые сохраненные параметры"),
                    ("Средняя уверенность", f"{decimal(output['confidence'].mean() * 100, 1)}%", "Среднее наибольших вероятностей", True),
                    ("Признаков", "48", "Порядок соответствует обучению"),
                ])
                display_columns = [column for column in ["run_id", "step", "target"] if column in output.columns]
                display = output[display_columns].copy() if display_columns else pd.DataFrame(index=output.index)
                display["Прогноз"] = output["prediction"].map(CLASS_RU)
                display["Уверенность"] = output["confidence"]
                if "target" in output.columns and output["target"].isin(CLASS_NAMES).all():
                    matches = (output["prediction"] == output["target"]).mean()
                    macro = f1_score(output["target"], output["prediction"], labels=CLASS_NAMES, average="macro", zero_division=0)
                    display["Совпадение"] = np.where(output["prediction"] == output["target"], "Да", "Нет")
                    st.caption(f"Доля совпадений: {decimal(matches * 100, 1)}%. Macro F1: {decimal(macro, 4)}.")
                st.dataframe(
                    display, width="stretch", hide_index=True, height=360,
                    column_config={"Уверенность": st.column_config.ProgressColumn(min_value=0.0, max_value=1.0, format="percent")},
                )
                st.download_button(
                    "Выгрузить прогнозы", csv_bytes(output), "прогнозы_по_окнам.csv", "text/csv",
                )
    note(
        "Для быстрых сбоев можно условно считать шаг равным одному часу. Тогда 26,5 шага соответствует "
        "примерно одним суткам. Это масштаб учебной демонстрации, а не подтвержденный заводской запас времени.",
        "copper",
    )
    app_footer()
