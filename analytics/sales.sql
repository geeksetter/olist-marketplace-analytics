-- name: summary
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
)
SELECT count(*) AS orders, count(DISTINCT customer_unique_id) AS unique_customers,
       coalesce(sum(selected_item_count), 0) AS items,
       coalesce(sum(selected_item_sales_brl), 0) AS item_sales_brl,
       coalesce(sum(selected_freight_brl), 0) AS freight_brl,
       round(sum(selected_item_sales_brl) / nullif(count(*), 0), 2) AS average_order_value_brl,
       count(*) FILTER (WHERE NOT has_payment) AS orders_without_payment
FROM selected;

-- name: monthly
WITH params AS (
    SELECT CAST(:start_at AS timestamp) AS start_at, CAST(:end_at AS timestamp) AS end_at
), selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), months AS (
    SELECT generate_series(date_trunc('month', start_at),
           date_trunc('month', end_at - interval '1 microsecond'), interval '1 month')::date AS month
    FROM params
), actual AS (
    SELECT date_trunc('month', order_purchase_timestamp)::date AS month,
           count(*) AS orders, count(DISTINCT customer_unique_id) AS unique_customers,
           sum(selected_item_sales_brl) AS item_sales_brl
    FROM selected GROUP BY 1
), source_activity AS (
    SELECT date_trunc('month', order_purchase_timestamp)::date AS month, count(*) AS source_orders
    FROM core.orders GROUP BY 1
), calendar AS (
    SELECT m.month, coalesce(a.orders, 0) AS orders,
           coalesce(a.unique_customers, 0) AS unique_customers,
           coalesce(a.item_sales_brl, 0) AS item_sales_brl,
           coalesce(s.source_orders, 0) AS source_orders,
           p.start_at <= m.month::timestamp AND p.end_at >= m.month + interval '1 month' AS full_month_in_request,
           coalesce(c.min_purchase_date <= m.month AND c.max_purchase_date >=
               (m.month + interval '1 month' - interval '1 day')::date, false) AS within_observed_date_span
    FROM months m CROSS JOIN params p CROSS JOIN analytics.source_coverage c
    LEFT JOIN actual a USING (month) LEFT JOIN source_activity s USING (month)
), lagged AS (
    SELECT *, lag(item_sales_brl) OVER w AS previous_month_item_sales_brl,
           lag(orders) OVER w AS previous_month_orders,
           full_month_in_request AND within_observed_date_span AND source_orders > 0
             AND lag(full_month_in_request AND within_observed_date_span AND source_orders > 0) OVER w
             AS calendar_comparison_allowed
    FROM calendar WINDOW w AS (ORDER BY month)
)
SELECT *, CASE WHEN calendar_comparison_allowed
               THEN round((item_sales_brl - previous_month_item_sales_brl) /
                          nullif(previous_month_item_sales_brl, 0), 6) END AS item_sales_mom_rate,
          CASE WHEN calendar_comparison_allowed
               THEN round((orders - previous_month_orders)::numeric / nullif(previous_month_orders, 0), 6)
          END AS orders_mom_rate
FROM lagged ORDER BY month;

-- name: coverage
SELECT *, 'Observed span is not a completeness guarantee; final statuses may be right-censored'::text AS caveat
FROM analytics.source_coverage;
