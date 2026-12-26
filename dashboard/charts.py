"""Plotly views: numeric conversion/axis scaling is presentation, never KPI logic."""

import plotly.graph_objects as go

from dashboard.ui import BLUE, GRAY, PALETTE, category_label, frame, money, month_label, number


def style(fig, height=350):
    fig.update_layout(template="plotly_white", height=height,
        margin=dict(l=8, r=26, t=15, b=15),
        font=dict(family="Arial, sans-serif", color="#334155", size=12),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", separators=", ",
        hoverlabel=dict(bgcolor="white", font_size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font_size=11))
    fig.update_xaxes(showgrid=False, zeroline=False, automargin=True, tickformat=",~g")
    fig.update_yaxes(gridcolor="#E5EAF2", zeroline=False, automargin=True, rangemode="tozero", tickformat=",~g")
    return fig


def monthly(rows, field, *, currency=False, color=BLUE):
    data = frame(rows)
    values = [float(row[field]) / (1000 if currency else 1) for row in rows]
    incomplete = [not row["full_month_in_request"] or not row["within_observed_date_span"] for row in rows]
    custom = [[month_label(row["month"]), money(row[field]) if currency else number(row[field]),
               "Неполный календарный период" if part else "Месяц внутри наблюдаемых границ"]
              for row, part in zip(rows, incomplete)]
    fig = go.Figure(go.Scatter(x=data["month"], y=values, mode="lines+markers", line=dict(color=color, width=2.5),
        marker=dict(size=7, symbol=["circle-open" if part else "circle" for part in incomplete], color=color),
        customdata=custom, hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>%{customdata[2]}<extra></extra>"))
    tick_rows = rows[::max(1, len(rows) // 8)]
    fig.update_xaxes(tickmode="array", tickvals=[row["month"] for row in tick_rows],
                     ticktext=[month_label(row["month"]) for row in tick_rows])
    fig.update_yaxes(title_text="тыс. BRL" if currency else "Заказы")
    return style(fig)


def categories(rows, field="item_sales_brl", limit=10):
    selected = sorted(rows, key=lambda row: row[field], reverse=True)[:limit][::-1]
    currency = field == "item_sales_brl"
    labels = [category_label(row["category_key"]) for row in selected]
    custom = [[category_label(row["category_key"]), money(row["item_sales_brl"]), number(row["items"]), number(row["orders"])] for row in selected]
    fig = go.Figure(go.Bar(x=[float(row[field]) / (1000 if currency else 1) for row in selected], y=labels,
        orientation="h", marker_color=BLUE if currency else "#0F766E", customdata=custom,
        hovertemplate="<b>%{customdata[0]}</b><br>Товары: %{customdata[1]}<br>Позиции: %{customdata[2]}<br>Заказы: %{customdata[3]}<extra></extra>"))
    fig.update_xaxes(title_text="тыс. BRL" if currency else "Товарные позиции", rangemode="tozero")
    fig.update_yaxes(showgrid=False, tickfont_size=11)
    return style(fig, height=max(310, len(selected) * 25 + 60))


def bars(labels, values, *, colors=BLUE, horizontal=False, unit="Покупатели", extra=None, height=340):
    texts = ["—" if value is None else number(value, 2 if unit == "Оценка, из 5" else 0) for value in values]
    trace = dict(marker_color=colors, customdata=extra or [[label, text] for label, text in zip(labels, texts)],
                 hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>")
    fig = go.Figure(go.Bar(x=values if horizontal else labels, y=labels if horizontal else values,
                          orientation="h" if horizontal else "v", **trace))
    if horizontal:
        fig.update_xaxes(title_text=unit, rangemode="tozero")
        fig.update_yaxes(showgrid=False)
    else:
        fig.update_yaxes(title_text=unit, range=[0, 5] if unit == "Оценка, из 5" else None)
    return style(fig, height)


def product_trend(monthly_rows, ranking, field):
    keys = [row["category_key"] for row in sorted(ranking, key=lambda row: row[field], reverse=True)[:5]]
    currency = field == "item_sales_brl"
    fig = go.Figure()
    for index, key in enumerate(keys):
        rows = [row for row in monthly_rows if row["category_key"] == key]
        fig.add_trace(go.Scatter(x=[row["month"] for row in rows],
            y=[float(row[field]) / (1000 if currency else 1) for row in rows], mode="lines+markers",
            line=dict(color=PALETTE[index], width=2.2), marker_size=5,
            name=category_label(key), customdata=[[month_label(row["month"]), money(row[field]) if currency else number(row[field])] for row in rows],
            hovertemplate="<b>%{fullData.name}</b><br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>"))
    months = sorted({row["month"] for row in monthly_rows})
    ticks = months[::max(1, len(months) // 8)]
    fig.update_xaxes(tickmode="array", tickvals=ticks, ticktext=[month_label(month) for month in ticks])
    fig.update_yaxes(title_text="тыс. BRL" if currency else "Товарные позиции")
    return style(fig, 390)
