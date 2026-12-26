import streamlit as st

from dashboard import charts
from dashboard.ui import AMBER, BLUE, VIOLET, empty_selection, metric_cards, number, page_data, percent, plot, table


def render():
    st.subheader("Покупатели")
    data = page_data("customers")
    s = data["summary"][0]
    metric_cards([
        ("Активные покупатели", number(s["active_customers"]), "Люди с подходящими заказами в выбранном периоде."),
        ("Новые в истории Olist", number(s["new_to_marketplace_customers"]), "Первая наблюдаемая покупка человека попадает в этот период."),
        ("Покупали до периода", number(s["returning_from_before_period_customers"]), f"Была покупка до начала периода в любой категории/регионе. Доля: {percent(s['returning_from_before_period_rate'])}."),
        ("Повторили в периоде", number(s["repeat_within_period_customers"]), f"Не менее двух заказов внутри текущей выборки. Доля: {percent(s['repeat_within_period_rate'])}."),
    ])
    st.caption("Покупки до периода и повторы внутри периода — разные признаки: один человек может иметь оба.")
    if empty_selection(s["active_customers"]):
        return
    left, right = st.columns(2)
    with left:
        st.subheader("Новые и покупавшие раньше")
        plot(charts.bars(["Новые", "Покупали до периода"], [s["new_to_marketplace_customers"], s["returning_from_before_period_customers"]],
                         colors=[BLUE, AMBER]), "customers_new_returning")
    with right:
        st.subheader("Частота заказов")
        plot(charts.bars([row["order_band"] for row in data["frequency"]], [row["customers"] for row in data["frequency"]], colors=VIOLET), "customers_frequency")
        st.caption(f"Заказов на человека в этой выборке: {number(s['orders_per_customer'], 2)}. Группы: 1, 2, 3–4 и 5+ заказов.")
    regions = sorted(data["regions"], key=lambda row: row["active_customers"], reverse=True)[:12][::-1]
    st.subheader("Покупатели по штатам")
    plot(charts.bars([row["customer_state"] for row in regions], [row["active_customers"] for row in regions],
                     horizontal=True, height=390), "customers_regions")
    st.caption("Показаны до 12 штатов по числу покупателей. Один человек может покупать в разных штатах; региональные уникальные аудитории не складываются.")
    with st.expander("Все штаты"):
        table(data["regions"], {"customer_state": "Штат", "orders": "Заказы", "active_customers": "Покупатели", "returning_from_before_period_customers": "Покупали до периода", "item_sales_brl": "Товары, BRL"})


if __name__ == "__main__":
    render()
