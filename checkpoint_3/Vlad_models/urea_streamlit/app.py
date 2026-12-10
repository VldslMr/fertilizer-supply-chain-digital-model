from pathlib import Path

import streamlit as st

from src.pages import (
    render_data, render_economics, render_models, render_overview, render_signal,
)
from src.ui import inject_styles, sidebar_brand, sidebar_footer, top_line

ROOT = Path(__file__).resolve().parent

st.set_page_config(
    page_title="Карбамид · Цифровой двойник",
    page_icon=str(ROOT / "assets" / "mark.svg"),
    layout="wide",
    initial_sidebar_state="auto",
)

inject_styles()
sidebar_brand()
page = st.sidebar.radio(
    "Разделы",
    ["Обзор", "Себестоимость", "Данные", "Модели", "Проверка сигнала"],
    label_visibility="collapsed",
)
sidebar_footer()
top_line()

pages = {
    "Обзор": render_overview,
    "Себестоимость": render_economics,
    "Данные": render_data,
    "Модели": render_models,
    "Проверка сигнала": render_signal,
}
pages[page]()
