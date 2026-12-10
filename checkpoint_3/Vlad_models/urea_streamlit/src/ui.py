import html

import streamlit as st

GRAPHITE = "#121923"
SLATE = "#293746"
STEEL = "#607487"
MIST = "#E7ECF1"
PAPER = "#F3F5F7"
COPPER = "#C9703E"
COPPER_LIGHT = "#E6B493"
LINE = "#C7D0D8"
WHITE = "#FFFFFF"
PALETTE = [COPPER, SLATE, STEEL, "#8C98A8"]


def inject_styles():
    st.markdown(f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600;700&display=swap');

    :root {{
        --graphite: {GRAPHITE};
        --slate: {SLATE};
        --steel: {STEEL};
        --mist: {MIST};
        --paper: {PAPER};
        --copper: {COPPER};
        --copper-light: {COPPER_LIGHT};
        --line: {LINE};
    }}
    html, body, [class*="css"], .stApp, .stMarkdown, button, input, select, textarea {{
        font-family: 'IBM Plex Sans', 'Segoe UI', sans-serif;
    }}
    .stApp {{ background: var(--paper); color: var(--graphite); }}
    [data-testid="stHeader"] {{ background: rgba(243, 245, 247, 0.94); }}
    [data-testid="stMainBlockContainer"] {{
        max-width: 1480px;
        padding: 3.1rem 3.2rem 4rem;
    }}
    [data-testid="stSidebar"] {{
        background: var(--graphite);
        border-right: 1px solid #344151;
    }}
    [data-testid="stSidebar"] > div:first-child {{ padding-top: 1.4rem; }}
    [data-testid="stSidebar"] .stMarkdown,
    [data-testid="stSidebar"] label,
    [data-testid="stSidebar"] p {{ color: #DCE3E9; }}
    [data-testid="stSidebar"] [role="radiogroup"] {{ gap: 0.25rem; }}
    [data-testid="stSidebar"] [data-testid="stRadioOption"] {{
        padding: 0.78rem 0.85rem;
        border-left: 2px solid transparent;
        transition: background 140ms ease, border-color 140ms ease;
    }}
    [data-testid="stSidebar"] [data-testid="stRadioOption"]:hover {{ background: #1B2633; }}
    [data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] {{
        background: #22303E;
        border-left-color: var(--copper);
    }}
    [data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child {{ display: none; }}
    [data-testid="stSidebar"] [role="radiogroup"] p {{ font-size: 0.94rem; font-weight: 500; }}
    [data-testid="stSidebar"] hr {{ border-color: #364454; }}
    [data-testid="stSidebarCollapseButton"] span {{ color: #DCE3E9 !important; }}
    #MainMenu, footer {{ visibility: hidden; }}
    [data-testid="stDecoration"], [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"] {{ display: none; }}

    h1, h2, h3, h4 {{ color: var(--graphite); letter-spacing: -0.025em; }}
    h1 {{ font-size: 2.55rem; line-height: 1.05; font-weight: 600; }}
    h2 {{ font-size: 1.65rem; font-weight: 600; }}
    h3 {{ font-size: 1.15rem; font-weight: 600; }}
    p {{ line-height: 1.55; }}
    a {{ color: var(--copper); }}
    code {{ font-family: 'IBM Plex Mono', monospace; color: var(--slate); }}

    .app-topline {{
        display: flex;
        justify-content: space-between;
        gap: 1rem;
        padding: 0 0 0.8rem;
        border-bottom: 1px solid var(--line);
        color: var(--steel);
        font-family: 'IBM Plex Mono', monospace;
        font-size: 0.68rem;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        margin-bottom: 2rem;
    }}
    .brand {{ padding: 0.25rem 0.35rem 1.6rem; }}
    .brand-mark {{
        width: 36px; height: 5px; background: var(--copper); margin-bottom: 1.15rem;
    }}
    .brand-title {{
        color: white; font-size: 1.55rem; line-height: 1; font-weight: 600;
        letter-spacing: 0.08em; margin-bottom: 0.65rem;
    }}
    .brand-subtitle {{ color: #93A3B2; font-size: 0.78rem; line-height: 1.55; max-width: 200px; }}
    .sidebar-label {{
        color: #8293A3; font-family: 'IBM Plex Mono', monospace; font-size: 0.66rem;
        letter-spacing: 0.12em; text-transform: uppercase; margin: 0 0.35rem 0.55rem;
    }}
    .sidebar-foot {{
        border-top: 1px solid #364454; margin-top: 1.4rem; padding: 1.1rem 0.35rem 0;
        color: #91A1B0; font-size: 0.75rem; line-height: 1.75;
    }}
    .sidebar-foot strong {{ color: #E4E9ED; font-weight: 500; }}

    .hero {{
        display: grid; grid-template-columns: 90px minmax(0, 1fr); gap: 1.7rem;
        border-top: 1px solid var(--graphite); padding-top: 1.15rem; margin-bottom: 2.4rem;
    }}
    .hero-number {{
        font-family: 'IBM Plex Mono', monospace; font-size: 3.7rem; line-height: 1;
        color: var(--copper); font-weight: 500; letter-spacing: -0.08em;
    }}
    .eyebrow {{
        color: var(--steel); font-family: 'IBM Plex Mono', monospace; font-size: 0.69rem;
        font-weight: 500; letter-spacing: 0.12em; text-transform: uppercase; margin-bottom: 0.65rem;
    }}
    .hero h1 {{ margin: 0 0 0.85rem; max-width: 1000px; }}
    .hero-description {{ color: #465565; font-size: 1rem; max-width: 880px; margin: 0; }}

    .metric-grid {{
        display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 1.5rem; margin: 0.6rem 0 2.2rem;
    }}
    .metric {{ border-top: 2px solid var(--slate); padding-top: 0.75rem; min-height: 112px; }}
    .metric.accent {{ border-top-color: var(--copper); }}
    .metric-label {{
        color: var(--steel); font-size: 0.72rem; text-transform: uppercase;
        letter-spacing: 0.07em; min-height: 32px;
    }}
    .metric-value {{
        color: var(--graphite); font-family: 'IBM Plex Mono', monospace;
        font-size: 2rem; line-height: 1.15; font-weight: 500; letter-spacing: -0.055em;
        margin: 0.35rem 0;
    }}
    .metric-note {{ color: #596878; font-size: 0.76rem; line-height: 1.4; }}

    .section-heading {{
        display: grid; grid-template-columns: 42px minmax(0, 1fr); gap: 0.8rem;
        align-items: start; margin: 2rem 0 1.1rem; padding-top: 0.8rem;
        border-top: 1px solid var(--line);
    }}
    .section-index {{ color: var(--copper); font-family: 'IBM Plex Mono', monospace; font-size: 0.78rem; padding-top: 0.25rem; }}
    .section-title {{ font-size: 1.3rem; font-weight: 600; letter-spacing: -0.02em; }}
    .section-subtitle {{ color: var(--steel); font-size: 0.83rem; margin-top: 0.3rem; max-width: 850px; }}

    .note {{
        border-left: 3px solid var(--steel); background: #E9EDF1;
        padding: 0.9rem 1.05rem; margin: 0.8rem 0 1.2rem;
        color: #394959; font-size: 0.84rem; line-height: 1.55;
    }}
    .note.copper {{ border-left-color: var(--copper); background: #F0E5DE; }}
    .note.dark {{ border-left-color: var(--copper); background: var(--slate); color: #EEF2F5; }}
    .note strong {{ color: var(--graphite); }}
    .note.dark strong {{ color: white; }}

    .process {{ display: grid; grid-template-columns: 1fr 24px 1fr 24px 1fr 24px 1fr 24px 1fr; gap: 0.25rem; align-items: stretch; margin: 1rem 0 1.5rem; }}
    .process-stage {{ border-top: 3px solid var(--steel); padding: 0.85rem 0.5rem 0.75rem 0; min-height: 130px; }}
    .process-stage.selected {{ border-top-color: var(--copper); background: var(--slate); padding-left: 0.8rem; padding-right: 0.8rem; }}
    .process-number {{ color: var(--steel); font-family: 'IBM Plex Mono', monospace; font-size: 0.68rem; }}
    .process-stage.selected .process-number {{ color: var(--copper-light); }}
    .process-name {{ font-size: 0.9rem; font-weight: 600; line-height: 1.25; margin: 0.6rem 0 0.35rem; }}
    .process-stage.selected .process-name {{ color: white; }}
    .process-detail {{ color: var(--steel); font-size: 0.72rem; line-height: 1.35; }}
    .process-stage.selected .process-detail {{ color: #C8D2DB; }}
    .process-arrow {{ color: var(--copper); align-self: center; text-align: center; font-size: 1.2rem; }}

    .plain-list {{ margin: 0; padding: 0; list-style: none; }}
    .plain-list li {{ padding: 0.7rem 0; border-bottom: 1px solid var(--line); font-size: 0.88rem; line-height: 1.45; }}
    .plain-list li::before {{ content: '·'; color: var(--copper); font-weight: 700; margin-right: 0.65rem; }}

    .prediction {{
        display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(180px, 0.7fr);
        gap: 1rem; background: var(--slate); color: white; padding: 1.4rem 1.5rem; margin: 0.8rem 0 1.4rem;
        border-top: 4px solid var(--copper);
    }}
    .prediction-label {{ color: #B9C5CF; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.08em; }}
    .prediction-value {{ font-size: 2rem; line-height: 1.15; font-weight: 600; margin: 0.4rem 0; }}
    .prediction-meta {{ color: #D5DDE4; font-size: 0.82rem; }}
    .prediction-score {{ font-family: 'IBM Plex Mono', monospace; color: var(--copper-light); font-size: 2.2rem; margin-top: 0.35rem; }}
    .truth-ok {{ color: #DCE5EC; font-weight: 600; }}
    .truth-bad {{ color: var(--copper-light); font-weight: 600; }}

    .formula {{
        font-family: 'IBM Plex Mono', monospace; font-size: 0.92rem; color: var(--slate);
        border-top: 1px solid var(--line); border-bottom: 1px solid var(--line);
        padding: 1rem 0; margin: 1rem 0;
    }}
    .small-mono {{ font-family: 'IBM Plex Mono', monospace; font-size: 0.73rem; color: var(--steel); }}
    .app-footer {{ border-top: 1px solid var(--line); margin-top: 3rem; padding-top: 1rem; color: var(--steel); font-size: 0.72rem; display: flex; justify-content: space-between; gap: 1rem; }}

    div[data-testid="stButton"] > button, div[data-testid="stDownloadButton"] > button {{
        border-radius: 0; border: 1px solid var(--slate); background: var(--slate); color: white;
        min-height: 2.65rem; font-weight: 500; box-shadow: none;
    }}
    div[data-testid="stButton"] > button:hover, div[data-testid="stDownloadButton"] > button:hover {{
        border-color: var(--copper); background: var(--copper); color: white;
    }}
    div[data-testid="stButton"] > button[kind="secondary"] {{ background: transparent; color: var(--slate); }}
    [data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="base-input"] {{
        border-radius: 0 !important; background-color: #FAFBFC;
    }}
    [data-baseweb="tag"] {{ border-radius: 0 !important; background: var(--mist); }}
    [data-testid="stSlider"] [role="slider"] {{ background: var(--copper); }}
    [data-testid="stSlider"] > div > div > div > div {{ background: var(--copper); }}
    .stTabs [data-baseweb="tab-list"] {{ gap: 1.3rem; border-bottom: 1px solid var(--line); }}
    .stTabs [data-baseweb="tab"] {{ border-radius: 0; padding-left: 0; padding-right: 0; font-weight: 500; }}
    .stTabs [aria-selected="true"] {{ color: var(--copper) !important; }}
    .stTabs [data-baseweb="tab-highlight"] {{ background: var(--copper); }}
    [data-testid="stDataFrame"] {{ border: 1px solid var(--line); }}
    [data-testid="stExpander"] {{ border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); }}
    [data-testid="stExpander"] details {{ border-radius: 0; }}
    [data-testid="stAlert"] {{
        border-radius: 0; background: #E9EDF1; color: var(--slate);
        border: 1px solid var(--line);
    }}
    .js-plotly-plot .plotly .modebar {{ opacity: 0.15; }}
    .js-plotly-plot .plotly .modebar:hover {{ opacity: 1; }}

    @media (max-width: 1000px) {{
        [data-testid="stMainBlockContainer"] {{ padding: 3.1rem 1.6rem 3rem; }}
        .metric-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        .process {{ grid-template-columns: 1fr; gap: 0; }}
        .process-stage {{ min-height: 0; padding: 0.7rem 0; }}
        .process-arrow {{ transform: rotate(90deg); height: 20px; }}
    }}
    @media (max-width: 640px) {{
        [data-testid="stMainBlockContainer"] {{ padding: 3.1rem 1rem 2.5rem; }}
        .app-topline {{ font-size: 0.58rem; }}
        .app-topline span:last-child {{ display: none; }}
        .hero {{ grid-template-columns: 1fr; gap: 0.55rem; }}
        .hero-number {{ font-size: 2.3rem; }}
        h1 {{ font-size: 2rem; }}
        .metric-grid {{ gap: 1rem; }}
        .metric-value {{ font-size: 1.6rem; }}
        .prediction {{ grid-template-columns: 1fr; }}
        .app-footer {{ display: block; }}
    }}
    </style>
    """, unsafe_allow_html=True)


def sidebar_brand():
    st.sidebar.markdown("""
    <div class="brand">
        <div class="brand-mark"></div>
        <div class="brand-title">КАРБАМИД</div>
        <div class="brand-subtitle">Физическая модель, экономика и ранняя диагностика сбоев</div>
    </div>
    <div class="sidebar-label">Разделы проекта</div>
    """, unsafe_allow_html=True)


def sidebar_footer():
    st.sidebar.markdown("""
    <div class="sidebar-foot">
        <strong>Данные проекта</strong><br>
        100 прогонов · 5000 окон<br>
        12 датчиков · 48 признаков<br><br>
        Синтетические показания.<br>
        Не заводская сигнализация.
    </div>
    """, unsafe_allow_html=True)


def top_line():
    st.markdown("""
    <div class="app-topline">
        <span>Годовой учебный проект · цифровой двойник</span>
        <span>Физика → данные → распознавание</span>
    </div>
    """, unsafe_allow_html=True)


def page_header(number, kicker, title, description):
    st.markdown(f"""
    <div class="hero">
        <div class="hero-number">{html.escape(number)}</div>
        <div>
            <div class="eyebrow">{html.escape(kicker)}</div>
            <h1>{html.escape(title)}</h1>
            <p class="hero-description">{html.escape(description)}</p>
        </div>
    </div>
    """, unsafe_allow_html=True)


def metric_row(items):
    cells = []
    for item in items:
        label, value, note = item[:3]
        accent = len(item) > 3 and item[3]
        cells.append(f"""
        <div class="metric{' accent' if accent else ''}">
            <div class="metric-label">{html.escape(str(label))}</div>
            <div class="metric-value">{html.escape(str(value))}</div>
            <div class="metric-note">{html.escape(str(note))}</div>
        </div>""")
    st.markdown(f'<div class="metric-grid">{"".join(cells)}</div>', unsafe_allow_html=True)


def section_heading(index, title, subtitle=""):
    subtitle_html = f'<div class="section-subtitle">{html.escape(subtitle)}</div>' if subtitle else ""
    st.markdown(f"""
    <div class="section-heading">
        <div class="section-index">{html.escape(index)}</div>
        <div><div class="section-title">{html.escape(title)}</div>{subtitle_html}</div>
    </div>
    """, unsafe_allow_html=True)


def note(text, kind=""):
    st.markdown(f'<div class="note {kind}">{text}</div>', unsafe_allow_html=True)


def app_footer():
    st.markdown("""
    <div class="app-footer">
        <span>Учебный проект по производству карбамида</span>
        <span>Результаты получены на синтетических данных</span>
    </div>
    """, unsafe_allow_html=True)
