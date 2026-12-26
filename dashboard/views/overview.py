import streamlit as st

from dashboard import charts
from dashboard.ui import calendar_note, empty_selection, metric_cards, money, number, page_data, plot, table


def render():
    st.subheader("Обзор")
    data = page_data("overview")
    s = data["summary"][0]
    metric_cards([
        ("Продажи товаров, BRL", money(s["item_sales_brl"], compact=True, suffix=False), f"Точная сумма: {money(s['item_sales_brl'])}. Стоимость выбранных позиций без доставки."),
        ("Заказы", number(s["orders"]), "Каждый доставленный заказ с выбранными товарами учитывается один раз."),
        ("Средний чек", money(s["average_order_value_brl"]), "Стоимость выбранных позиций / число подходящих заказов. Без доставки."),
        ("Уникальные покупатели", number(s["unique_customers"]), "Люди по customer_unique_id, а не записи отдельных заказов."),
    ])
    if empty_selection(s["orders"]):
        return
    left, right = st.columns([1.35, 1])
    with left:
        st.subheader("Продажи по месяцам")
        plot(charts.monthly(data["monthly"], "item_sales_brl", currency=True), "overview_sales")
    with right:
        st.subheader("Категории по продажам")
        plot(charts.categories(data["categories"]), "overview_categories")
    st.subheader("Заказы по месяцам")
    plot(charts.monthly(data["monthly"], "orders", color="#0F766E"), "overview_orders")
    calendar_note(data["monthly"])
    st.caption("Число заказов по категориям может пересекаться: один заказ содержит товары разных категорий.")
    with st.expander("Месячные значения"):
        table(data["monthly"], {"month": "Месяц", "orders": "Заказы", "item_sales_brl": "Товары, BRL", "full_month_in_request": "Полный месяц запроса", "within_observed_date_span": "Внутри наблюдаемых границ", "item_sales_mom_rate": "Изменение к месяцу, доля"})


if __name__ == "__main__":
    render()
