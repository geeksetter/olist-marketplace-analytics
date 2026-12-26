import streamlit as st

from dashboard import charts
from dashboard.ui import empty_selection, metric_cards, money, number, page_data, plot, table


def render():
    st.subheader("Товары")
    data = page_data("products")
    s = data["summary"][0]
    metric_cards([
        ("Проданные позиции", number(s["items"]), "Число выбранных товарных позиций в доставленных заказах."),
        ("Категории", number(s["categories"]), "Разные категории среди выбранных позиций; неизвестная категория сохранена."),
        ("Средняя цена позиции", money(s["average_item_price_brl"]), "Общая стоимость выбранных позиций / их число. Рассчитано SQL, не как среднее категориальных средних."),
        ("Продажи товаров, BRL", money(s["item_sales_brl"], compact=True, suffix=False), f"Точная сумма: {money(s['item_sales_brl'])}. Без доставки."),
    ])
    if empty_selection(s["orders"]):
        return
    ranking = st.radio("Показатель рейтинга", ["Стоимость товаров", "Количество позиций"], horizontal=True, key="product_ranking")
    field = "item_sales_brl" if ranking == "Стоимость товаров" else "items"
    st.subheader("Ведущие категории")
    plot(charts.categories(data["categories"], field), "products_categories")
    st.caption("До 10 категорий. Названия сохранены из классификации Olist; полное название и точные значения доступны в подсказке.")
    st.subheader("Динамика выбранной категории" if st.session_state["dashboard_context"]["category"] else "Динамика пяти ведущих категорий")
    plot(charts.product_trend(data["monthly"], data["categories"], field), "products_monthly")
    if any(not row["full_month_in_request"] or not row["within_observed_date_span"] for row in data["monthly"]):
        st.caption("Первый и последний месяцы могут быть неполными. Пустые месяцы сохранены с нулевыми суммами и количествами.")
    with st.expander("Все категории"):
        table(data["categories"], {"product_category_name": "Категория", "items": "Позиции", "orders": "Уникальные заказы", "item_sales_brl": "Товары, BRL", "average_item_price_brl": "Средняя цена, BRL"})


if __name__ == "__main__":
    render()
