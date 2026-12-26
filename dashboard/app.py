"""Launch from project root: python -m streamlit run dashboard/app.py"""

import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from dashboard.data import DataUnavailable, load_options, refresh_data
from dashboard.ui import category_label, show_error


st.set_page_config(page_title="Marketplace Analytics", page_icon="📊", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<style>
    .stApp {background: #F6F8FC;}
    .block-container {max-width: 1480px; padding-top: 2rem; padding-bottom: 3rem;}
    h1, h2, h3 {color: #172554; letter-spacing: -.025em;}
    h1 {font-size: 2rem !important;}
    section[data-testid="stSidebar"] {background: #FFF; border-right: 1px solid #E4EAF3;}
    div[data-testid="stMetric"] {background: #FFF; border-color: #E4EAF3; border-radius: 12px; padding: 4px;}
    div[data-testid="stMetricValue"] {font-size: 1.75rem; color: #172554; font-weight: 650;}
    [data-testid="stMetricLabel"] {min-height: 2.4rem; color: #526174;}
    [data-testid="stMetricLabel"] [data-testid="stMarkdownContainer"] {display: block; overflow: visible; -webkit-line-clamp: unset; white-space: normal;}
    [data-testid="stMetricLabel"] p {white-space: normal; overflow: visible; text-overflow: clip;}
    div[data-testid="stPlotlyChart"] {background: #FFF; border-radius: 12px; padding: 8px 3px;}
    [data-testid="stSidebarNav"] a {font-size: .98rem;}
    @media (max-width: 800px) {.block-container {padding: 1.25rem 1rem;} h1 {font-size: 1.6rem !important;}}
</style>""", unsafe_allow_html=True)

page = st.navigation([
    st.Page("views/overview.py", title="Обзор", url_path="overview", default=True),
    st.Page("views/customers.py", title="Покупатели", url_path="customers"),
    st.Page("views/products.py", title="Товары", url_path="products"),
    st.Page("views/delivery.py", title="Доставка", url_path="delivery"),
])
st.title("Marketplace Analytics")

with st.sidebar:
    st.header("Фильтры")
    if st.button("Обновить данные", width="stretch", help="Очистить кеш всех страниц после загрузки новых данных"):
        refresh_data()
        st.session_state["refresh_requested"] = True
    st.caption("Кеш — до 5 минут. Кнопка обновляет все страницы.")

try:
    options = load_options()
except DataUnavailable as error:
    show_error(error)
    st.stop()

metadata = options["metadata"][0]
if not metadata["source_orders"]:
    st.warning("В базе пока нет заказов. Загрузите данные, затем нажмите «Обновить данные».")
    st.stop()

first, last = metadata["min_purchase_date"], metadata["max_purchase_date"]
st.caption(f"Исторические данные Olist · {first:%d.%m.%Y} — {last:%d.%m.%Y} · Валюта BRL")
with st.sidebar:
    dates = st.date_input("Период покупок", value=(first, last), min_value=first, max_value=last,
                          format="DD.MM.YYYY", key="filter_period")
    category = st.selectbox("Категория товаров", [None] + [row["category_key"] for row in options["categories"]],
                            format_func=category_label, placeholder="Все категории", key="filter_category")
    state = st.selectbox("Штат покупателя", [None] + [row["customer_state"] for row in options["states"]],
                         format_func=lambda value: "Все штаты" if value is None else value, placeholder="Все штаты", key="filter_state")
    st.caption("Фильтры действуют на все показатели текущей страницы и сохраняются при переходах.")

if len(dates) != 2:
    st.info("Выберите дату окончания периода.")
    st.stop()
start_date, end_date = dates
st.session_state["dashboard_context"] = {
    "start": start_date.isoformat(), "end": (end_date + timedelta(days=1)).isoformat(),
    "category": category, "state": state,
    "scope": f"{start_date:%d.%m.%Y} — {end_date:%d.%m.%Y} · {category_label(category)} · {state or 'Все штаты'}",
}
st.caption("Доставленные заказы с товарными позициями. Продажи и средний чек — без доставки.")
page.run()
if st.session_state.pop("refresh_requested", False):
    st.sidebar.success("Данные обновлены")

with st.expander("Как читать показатели"):
    st.markdown("""
    **Период** относится к дате покупки; выбранная конечная дата включается целиком.
    **Категория** ограничивает суммы её позициями; средний чек категории — её сумма на подходящий заказ.
    **Новые покупатели** — впервые наблюдаемые в истории Olist. Покупки до периода проверяются по всей истории,
    даже если раньше человек выбирал другую категорию или регион.
    Итоговые статусы известны на момент выгрузки. Границы наблюдаемых дат не гарантируют полноту каждого месяца.
    """)
