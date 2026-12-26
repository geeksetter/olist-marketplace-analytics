from decimal import Decimal

import pandas as pd

from research.statistics import decimal_sum


def analyze(orders, monthly, daily, config):
    sales = orders.loc[orders.is_completed_sale].copy()
    compare = sales.loc[sales.order_purchase_timestamp.dt.year.isin(config["comparison_years"]) &
                        sales.order_purchase_timestamp.dt.month.isin(config["comparison_months"])].copy()
    compare["year"] = compare.order_purchase_timestamp.dt.year
    summaries = []
    for year, group in compare.groupby("year"):
        amount = decimal_sum(group.item_sales_brl)
        summaries.append({"year": int(year), "orders": len(group), "item_sales_brl": amount,
            "items": int(group.item_count.sum()), "average_order_value_brl": amount/len(group),
            "items_per_order": float(group.item_count.mean()),
            "mean_item_price_brl": amount/int(group.item_count.sum()),
            "multiple_category_share": float(group.category_count.gt(1).mean())})
    before, after = summaries
    n0,n1 = Decimal(before["orders"]),Decimal(after["orders"])
    a0,a1 = before["average_order_value_brl"],after["average_order_value_brl"]
    order_effect = (n1-n0)*(a1+a0)/2
    aov_effect = (a1-a0)*(n1+n0)/2
    sales_change = after["item_sales_brl"]-before["item_sales_brl"]
    assert order_effect+aov_effect == sales_change
    # Mutually exclusive cells: primary category (top ten by pooled order count) x state (top three).
    top_categories = compare.primary_category.value_counts().head(10).index.tolist()
    top_states = compare.customer_state.value_counts().head(3).index.tolist()
    compare["category_group"] = compare.primary_category.where(compare.primary_category.isin(top_categories),"__other__")
    compare["state_group"] = compare.customer_state.where(compare.customer_state.isin(top_states),"__other__")
    grouped = compare.groupby(["year","category_group","state_group"],observed=True).agg(
        orders=("order_id","size"),sales=("item_sales_brl",lambda series: decimal_sum(series))).reset_index()
    before_cells = grouped.loc[grouped.year.eq(before["year"])].set_index(["category_group","state_group"])
    after_cells = grouped.loc[grouped.year.eq(after["year"])].set_index(["category_group","state_group"])
    cells = []
    for key in sorted(set(before_cells.index)|set(after_cells.index)):
        left = before_cells.loc[key] if key in before_cells.index else None
        right = after_cells.loc[key] if key in after_cells.index else None
        count0,count1 = (int(left.orders) if left is not None else 0),(int(right.orders) if right is not None else 0)
        w0,w1 = Decimal(count0)/n0,Decimal(count1)/n1
        mu0 = left.sales/Decimal(count0) if count0 else right.sales/Decimal(count1)
        mu1 = right.sales/Decimal(count1) if count1 else mu0
        cells.append({"category_group":key[0],"state_group":key[1],"orders_2017":count0,"orders_2018":count1,
            "aov_2017":mu0,"aov_2018":mu1,"mix_contribution_brl":(w1-w0)*(mu1+mu0)/2,
            "within_contribution_brl":(mu1-mu0)*(w1+w0)/2})
    mix = sum((r["mix_contribution_brl"] for r in cells),Decimal(0))
    within = sum((r["within_contribution_brl"] for r in cells),Decimal(0))
    assert abs(mix+within-(a1-a0)) < Decimal("0.000000000000000000001")
    paired=[]
    for month in config["comparison_months"]:
        left=monthly.loc[pd.to_datetime(monthly.month).dt.year.eq(before["year"]) & pd.to_datetime(monthly.month).dt.month.eq(month)].iloc[0]
        right=monthly.loc[pd.to_datetime(monthly.month).dt.year.eq(after["year"]) & pd.to_datetime(monthly.month).dt.month.eq(month)].iloc[0]
        assert left.observed_days==left.calendar_days and right.observed_days==right.calendar_days
        paired.append({"month":month,"sales_2017":left.item_sales_brl,"sales_2018":right.item_sales_brl,
            "orders_2017":int(left.orders),"orders_2018":int(right.orders),
            "sales_growth":right.item_sales_brl/left.item_sales_brl-1})
    category_growth=[]
    for category,group in compare.groupby("primary_category",observed=True):
        amount={int(y):decimal_sum(g.item_sales_brl) for y,g in group.groupby("year")}
        category_growth.append({"category":category,"sales_2017":amount.get(2017,Decimal(0)),
            "sales_2018":amount.get(2018,Decimal(0)),"pooled_orders":len(group)})
    # Parquet stores a single decimal scale per column (0 becomes 0.00).
    # Normalize BRL before comparing SQL and notebook snapshots.
    for frame in (monthly, daily):
        frame["item_sales_brl"] = frame["item_sales_brl"].map(
            lambda amount: amount.quantize(Decimal("0.01"))
        )
    series=[]
    for _,row in monthly.iterrows():
        month=pd.Timestamp(row.month)
        regular = config["stable_start"] <= month.strftime("%Y-%m-%d") < config["stable_end_exclusive"]
        series.append({**row.to_dict(),"regular_comparison_month":regular,
            "all_calendar_days_observed":bool(row.observed_days==row.calendar_days)})
    tail=daily.loc[daily.purchase_date.ge(pd.Timestamp("2018-07-01").date())].copy()
    last_sale=sales.order_purchase_timestamp.max()
    after_last=orders.loc[orders.order_purchase_timestamp.gt(last_sale)]
    return {"periods":summaries,"paired_months":paired,
        "growth":{"sales":after["item_sales_brl"]/before["item_sales_brl"]-1,"orders":n1/n0-1,"aov":a1/a0-1,
            "sales_delta_brl":sales_change,"order_count_contribution_brl":order_effect,"aov_contribution_brl":aov_effect,
            "order_count_contribution_share":order_effect/sales_change,
            "aov_delta_brl":a1-a0,"mix_aov_contribution_brl":mix,"within_cell_aov_contribution_brl":within},
        "mix_cells":cells,"mix_categories":top_categories,"mix_states":top_states,
        "category_growth":sorted(category_growth,key=lambda row:-row["pooled_orders"]),
        "monthly":series,"tail_daily":tail.to_dict("records"),
        "last_completed_purchase":last_sale.isoformat(),"orders_after_last_completed_purchase":len(after_last),
        "statuses_after_last_completed":{str(key):int(value) for key,value in after_last.order_status.value_counts().items()}}
