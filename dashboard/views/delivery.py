import streamlit as st

from dashboard import charts
from dashboard.ui import BLUE, RED, TEAL, empty_selection, metric_cards, number, page_data, percent, plot, table


def render():
    st.subheader("Доставка")
    data = page_data("delivery")
    s = data["summary"][0]
    metric_cards([
        ("Средний срок, дней", number(s["average_delivery_days"], 2), "От покупки до получения. Только заказы с известным неотрицательным сроком."),
        ("Медианный срок, дней", number(s["median_delivery_days"], 2), "Непрерывная медиана сроков доставки, рассчитанная PostgreSQL."),
        ("Доставки с опозданием", percent(s["late_delivery_rate"]), f"Позднее обещанной календарной даты: {number(s['late_orders'])} из {number(s['lateness_observed_orders'])} с известным сроком."),
        ("Оценка покупателей", number(s["average_latest_review_score"], 2), f"Из 5. По одному последнему отзыву на заказ; заказов с отзывом: {number(s['reviewed_orders'])}."),
    ])
    if empty_selection(s["orders"]):
        return
    st.caption(f"Заказов: {number(s['orders'])}. Срок известен для {number(s['duration_observed_orders'])}; отзыв есть у {number(s['reviewed_orders'])} ({percent(s['review_coverage_rate'])}).")
    if s["missing_delivery_date_orders"] or s["invalid_delivery_date_orders"]:
        st.info(f"Нет даты получения: {number(s['missing_delivery_date_orders'])}. Некорректный срок: {number(s['invalid_delivery_date_orders'])}. Эти заказы не входят в средние сроки и долю опозданий.")
    regions = sorted(data["regions"], key=lambda row: row["orders"], reverse=True)[:12][::-1]
    left, right = st.columns(2)
    with left:
        st.subheader("Сроки по штатам")
        plot(charts.bars([row["customer_state"] for row in regions], [None if row["average_delivery_days"] is None else float(row["average_delivery_days"]) for row in regions],
            horizontal=True, colors=TEAL, unit="Дни", height=400,
            extra=[[row["customer_state"], f"{number(row['average_delivery_days'], 2)} дня · {number(row['duration_observed_orders'])} заказов"] for row in regions]), "delivery_regions_days")
    with right:
        st.subheader("Опоздания по штатам")
        plot(charts.bars([row["customer_state"] for row in regions], [None if row["late_delivery_rate"] is None else float(row["late_delivery_rate"]) * 100 for row in regions],
            horizontal=True, colors=BLUE, unit="Доля опозданий, %", height=400,
            extra=[[row["customer_state"], f"{percent(row['late_delivery_rate'])} · {number(row['late_orders'])} из {number(row['lateness_observed_orders'])}"] for row in regions]), "delivery_regions_late")
    st.caption("Одни и те же 12 штатов по числу заказов. Учитывайте размер выборки в подсказках. Обещанная дата трактуется как календарный день.")
    st.subheader("Оценки и опоздания")
    groups = {row["delivery_group"]: row for row in data["reviews"]}
    selected = [groups[key] for key in ("on_time", "late")]
    labels = ["Вовремя", "С опозданием"]
    plot(charts.bars(labels, [None if row["average_latest_review_score"] is None else float(row["average_latest_review_score"]) for row in selected],
        colors=[TEAL, RED], unit="Оценка, из 5", extra=[[label, f"Оценка {number(row['average_latest_review_score'], 2)} из 5 · {number(row['reviewed_orders'])} отзывов"] for label, row in zip(labels, selected)]), "delivery_reviews")
    st.caption("По одному последнему отзыву на заказ. Сравнение показывает связь, но не доказывает, что задержка стала причиной оценки.")
    with st.expander("Все штаты и размеры выборок"):
        table(data["regions"], {"customer_state": "Штат", "orders": "Заказы", "duration_observed_orders": "Известный срок", "average_delivery_days": "Среднее, дни", "lateness_observed_orders": "Известно опоздание", "late_orders": "Опоздали", "late_delivery_rate": "Доля опозданий", "reviewed_orders": "Заказы с отзывом"})


if __name__ == "__main__":
    render()
