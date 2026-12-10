import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.data import CLASS_NAMES, CLASS_SHORT, SENSOR_INFO
from src.ui import COPPER, COPPER_LIGHT, GRAPHITE, LINE, MIST, PALETTE, PAPER, SLATE, STEEL


def finish_figure(fig, height=390, legend=False):
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "IBM Plex Sans, Segoe UI, sans-serif", "color": GRAPHITE, "size": 12},
        margin={"l": 20, "r": 20, "t": 30, "b": 20},
        hoverlabel={"bgcolor": GRAPHITE, "font": {"color": "white"}},
        showlegend=legend,
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None},
    )
    fig.update_xaxes(
        gridcolor="#DDE3E8", linecolor=LINE, zeroline=False,
        tickfont={"color": STEEL}, title_font={"color": STEEL},
    )
    fig.update_yaxes(
        gridcolor="#DDE3E8", linecolor=LINE, zeroline=False,
        tickfont={"color": STEEL}, title_font={"color": STEEL},
    )
    return fig


def run_trajectory(run, sensors, normalize=False, window=None):
    fig = go.Figure()
    plot_data = run.copy()
    for index, sensor in enumerate(sensors):
        values = plot_data[sensor].astype(float)
        if normalize:
            deviation = values.std(ddof=0)
            values = (values - values.mean()) / (deviation if deviation else 1)
        name, unit = SENSOR_INFO[sensor]
        label = name if normalize else f"{name}, {unit}"
        fig.add_trace(go.Scatter(
            x=plot_data["step"], y=values, mode="lines", name=label,
            line={"color": PALETTE[index % len(PALETTE)], "width": 2.1},
            hovertemplate="Шаг %{x}<br>%{y:.4g}<extra>" + label + "</extra>",
        ))
    fault_start = run["fault_start"].dropna()
    accident = run["accident_step"].dropna()
    if len(fault_start):
        fig.add_vline(x=float(fault_start.iloc[0]), line_color=COPPER, line_width=1.5, line_dash="dash")
        fig.add_annotation(x=float(fault_start.iloc[0]), y=1.04, yref="paper", text="Начало сбоя",
                           showarrow=False, font={"color": COPPER, "size": 11}, xanchor="left")
    if len(accident):
        fig.add_vline(x=float(accident.iloc[0]), line_color=GRAPHITE, line_width=1.5)
        fig.add_annotation(x=float(accident.iloc[0]), y=0.93, yref="paper", text="Аварийный порог",
                           showarrow=False, font={"color": GRAPHITE, "size": 11}, xanchor="right")
    if window is not None:
        start, end = window
        fig.add_vrect(x0=start, x1=end, fillcolor=COPPER_LIGHT, opacity=0.18, line_width=0)
    fig.update_xaxes(title="Шаг прогона")
    fig.update_yaxes(title="Нормированное значение" if normalize else "Показание")
    return finish_figure(fig, height=430, legend=True)


def cost_comparison(table, selected_technology):
    ordered = table.sort_values("Стоимость газа, долларов за тонну", ascending=True)
    colors = [COPPER if value == selected_technology else SLATE for value in ordered["Технология"]]
    fig = go.Figure(go.Bar(
        x=ordered["Стоимость газа, долларов за тонну"],
        y=ordered["Технология"], orientation="h", marker_color=colors,
        text=ordered["Стоимость газа, долларов за тонну"].map(lambda value: f"{value:,.0f}".replace(",", " ")),
        textposition="outside", cliponaxis=False,
        hovertemplate="%{y}<br>%{x:.2f} долларов за тонну<extra></extra>",
    ))
    fig.update_xaxes(title="Доллары за тонну карбамида", rangemode="tozero")
    fig.update_yaxes(title="", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(margin={"l": 20, "r": 70, "t": 25, "b": 40})
    return finish_figure(fig, height=390)


def window_class_chart(frame):
    counts = frame["target"].value_counts().reindex(CLASS_NAMES, fill_value=0)
    labels = [CLASS_SHORT[value] for value in CLASS_NAMES]
    fig = go.Figure(go.Bar(
        x=labels, y=counts.values, marker_color=[SLATE, COPPER, STEEL, "#8C98A8"],
        text=counts.values, textposition="outside", cliponaxis=False,
        hovertemplate="%{x}<br>%{y} окон<extra></extra>",
    ))
    fig.update_yaxes(title="Число окон", rangemode="tozero")
    fig.update_xaxes(title="")
    return finish_figure(fig, height=330)


def model_score_chart(metrics):
    order = ["Тривиальная модель", "Пороговая сигнализация",
             "Метод k ближайших соседей", "Логистическая регрессия"]
    short = {
        "Тривиальная модель": "Тривиальная",
        "Пороговая сигнализация": "Пороги",
        "Метод k ближайших соседей": "Метод соседей",
        "Логистическая регрессия": "Логистическая",
    }
    values = [metrics[name]["test_macro_f1"] for name in order]
    fig = go.Figure(go.Bar(
        x=[short[name] for name in order], y=values,
        marker_color=["#A9B4BE", STEEL, SLATE, COPPER],
        text=[f"{value:.4f}".replace(".", ",") for value in values],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{x}<br>Macro F1 = %{y:.4f}<extra></extra>",
    ))
    fig.update_yaxes(title="Macro F1 на проверке", range=[0, 1.03])
    fig.update_xaxes(title="")
    return finish_figure(fig, height=370)


def confusion_chart(matrix):
    values = np.asarray(matrix)
    labels = [CLASS_SHORT[value] for value in CLASS_NAMES]
    fig = go.Figure(go.Heatmap(
        z=values, x=labels, y=labels,
        colorscale=[[0, PAPER], [0.35, MIST], [1, SLATE]],
        showscale=False, text=values, texttemplate="%{text}",
        hovertemplate="Факт: %{y}<br>Прогноз: %{x}<br>Окон: %{z}<extra></extra>",
    ))
    fig.update_xaxes(title="Прогноз", side="bottom")
    fig.update_yaxes(title="Фактический класс", autorange="reversed")
    return finish_figure(fig, height=410)


def probability_chart(probabilities, predicted):
    order = list(reversed(CLASS_NAMES))
    value_map = dict(zip(CLASS_NAMES, probabilities))
    labels = [CLASS_SHORT[value] for value in order]
    values = [value_map[value] for value in order]
    colors = [COPPER if value == predicted else SLATE for value in order]
    fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h", marker_color=colors,
        text=[f"{value:.1%}".replace(".", ",") for value in values],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{y}<br>%{x:.2%}<extra></extra>",
    ))
    fig.update_xaxes(title="Вероятность", range=[0, 1.12], tickformat=".0%")
    fig.update_yaxes(title="", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(margin={"l": 10, "r": 55, "t": 20, "b": 35})
    return finish_figure(fig, height=300)


def coefficient_chart(coefficients, count=14):
    selected = coefficients.head(count).sort_values("Коэффициент", ascending=True)
    labels = selected["Датчик"] + " · " + selected["Статистика"]
    colors = [COPPER if value < 0 else SLATE for value in selected["Коэффициент"]]
    fig = go.Figure(go.Bar(
        x=selected["Коэффициент"], y=labels, orientation="h", marker_color=colors,
        hovertemplate="%{y}<br>Коэффициент %{x:.4f}<extra></extra>",
    ))
    fig.add_vline(x=0, line_color=LINE, line_width=1)
    fig.update_xaxes(title="Коэффициент после масштабирования")
    fig.update_yaxes(title="", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(margin={"l": 10, "r": 25, "t": 20, "b": 40})
    return finish_figure(fig, height=520)
