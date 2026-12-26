"""Formatting and shared widgets only; business calculations stay in SQL."""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from dashboard.data import DataUnavailable, load_page


BLUE, TEAL, AMBER, VIOLET, RED, GRAY = "#2563EB", "#0F766E", "#D97706", "#7C3AED", "#DC2626", "#64748B"
PALETTE = [BLUE, TEAL, VIOLET, AMBER, "#0891B2"]
MONTHS = ("янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек")


def number(value, digits=0):
    if value is None or pd.isna(value):
        return "—"
    value = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f"{value:,.{digits}f}".replace(",", "\u202f").replace(".", ",")


def money(value, compact=False, suffix=True):
    if value is None:
        return "—"
    amount = Decimal(str(value))
    if compact and abs(amount) >= 1000000:
        label = number(amount / 1000000, 2) + " млн"
    elif compact and abs(amount) >= 10000:
        label = number(amount / 1000, 2) + " тыс."
    else:
        label = number(amount, 2)
    return label + (" BRL" if suffix else "")


def percent(value):
    return "—" if value is None else number(Decimal(str(value)) * 100, 2) + " %"


def category_label(value):
    if value is None:
        return "Все категории"
    return "Без категории" if value == "__unknown__" else value.replace("_", " ")


def month_label(value):
    value = pd.Timestamp(value)
    return f"{MONTHS[value.month - 1]} {value.year}"


def frame(rows):
    result = pd.DataFrame(rows)
    for col in result.columns:
        if result[col].map(lambda value: isinstance(value, Decimal)).any():
            result[col] = result[col].map(lambda value: float(value) if isinstance(value, Decimal) else value)
    return result


def metric_cards(cards):
    for column, (label, value, help_text) in zip(st.columns(len(cards)), cards):
        column.metric(label, value, help=help_text, border=True)


def show_error(error):
    if error.kind == "not_prepared":
        st.error("Аналитические данные ещё не подготовлены.")
        st.info("Загрузите данные и подготовьте аналитический слой, затем нажмите «Обновить данные».")
    elif error.kind == "configuration":
        st.error("Параметры подключения заданы некорректно.")
        st.info("Проверьте локальную конфигурацию и перезапустите приложение.")
    else:
        st.error("Не удалось получить данные из PostgreSQL.")
        st.info("Проверьте доступность базы и параметры подключения, затем нажмите «Обновить данные».")


def page_data(page):
    context = st.session_state["dashboard_context"]
    try:
        with st.spinner("Загружаем показатели…"):
            payload = load_page(page, context["start"], context["end"], context["category"], context["state"])
    except DataUnavailable as error:
        show_error(error)
        st.stop()
    st.session_state["last_dashboard_payload"] = payload
    fetched = datetime.fromisoformat(payload["fetched_at_utc"]).astimezone(ZoneInfo("Europe/Moscow"))
    st.caption(f"{context['scope']} · Получено {fetched:%H:%M:%S} МСК")
    return payload["results"]


def empty_selection(count):
    if not count:
        st.info("За выбранный период с этими фильтрами доставленных заказов нет. Измените период, категорию или штат.")
        return True
    return False


def plot(figure, key):
    st.plotly_chart(figure, width="stretch", key=key,
                    config={"displaylogo": False, "scrollZoom": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]})


def calendar_note(rows):
    if any(not row["full_month_in_request"] or not row["within_observed_date_span"] for row in rows):
        st.caption("Пустые маркеры — неполный месяц запроса или граница наблюдаемого периода. Для них сравнение MoM не рассчитывается.")
    if all(row.get("item_sales_mom_rate") is None for row in rows):
        st.caption("Для выбранного периода нет сопоставимой пары месяцев с ненулевой базой. Сравнение с предыдущим месяцем недоступно.")


def table(rows, columns):
    if not rows:
        return
    data = frame(rows)[list(columns)].rename(columns=columns)
    st.dataframe(data, hide_index=True, width="stretch")
