-- name: summary
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), people AS (
    SELECT customer_unique_id, count(*) AS period_orders,
           sum(selected_item_sales_brl) AS period_item_sales_brl
    FROM selected GROUP BY customer_unique_id
), classified AS (
    SELECT p.*, h.first_purchase_timestamp < CAST(:start_at AS timestamp) AS bought_before_period
    FROM people p JOIN analytics.customer_history h USING (customer_unique_id)
)
SELECT count(*) AS active_customers,
       count(*) FILTER (WHERE period_orders >= 2) AS repeat_within_period_customers,
       round(count(*) FILTER (WHERE period_orders >= 2)::numeric / nullif(count(*), 0), 6) AS repeat_within_period_rate,
       count(*) FILTER (WHERE bought_before_period) AS returning_from_before_period_customers,
       round(count(*) FILTER (WHERE bought_before_period)::numeric / nullif(count(*), 0), 6) AS returning_from_before_period_rate,
       count(*) FILTER (WHERE NOT bought_before_period) AS new_to_marketplace_customers,
       coalesce(sum(period_orders), 0) AS orders,
       round(avg(period_orders), 4) AS orders_per_customer,
       coalesce(sum(period_item_sales_brl), 0) AS item_sales_brl,
       round(sum(period_item_sales_brl) / nullif(sum(period_orders), 0), 2) AS average_order_value_brl
FROM classified;

-- name: details
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), people AS (
    SELECT customer_unique_id, count(*) AS period_orders,
           min(order_purchase_timestamp) AS first_selected_order,
           max(order_purchase_timestamp) AS last_selected_order,
           sum(selected_item_sales_brl) AS period_item_sales_brl
    FROM selected GROUP BY customer_unique_id
), before_period AS (
    SELECT f.customer_unique_id, count(*) AS orders_before_period
    FROM analytics.order_facts f JOIN people p USING (customer_unique_id)
    WHERE f.is_completed_sale AND f.order_purchase_timestamp < CAST(:start_at AS timestamp)
    GROUP BY f.customer_unique_id
)
SELECT p.*, h.first_purchase_timestamp AS first_observed_marketplace_purchase,
       coalesce(b.orders_before_period, 0) AS orders_before_period,
       h.first_purchase_timestamp < CAST(:start_at AS timestamp) AS bought_before_period,
       p.period_orders >= 2 AS repeat_within_period
FROM people p JOIN analytics.customer_history h USING (customer_unique_id)
LEFT JOIN before_period b USING (customer_unique_id)
ORDER BY p.period_orders DESC, p.customer_unique_id;

-- name: by_region
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
)
SELECT s.customer_state, count(*) AS orders,
       count(DISTINCT s.customer_unique_id) AS active_customers,
       count(DISTINCT s.customer_unique_id) FILTER (WHERE h.first_purchase_timestamp < CAST(:start_at AS timestamp))
           AS returning_from_before_period_customers,
       sum(s.selected_item_sales_brl) AS item_sales_brl
FROM selected s JOIN analytics.customer_history h USING (customer_unique_id)
GROUP BY s.customer_state ORDER BY orders DESC, s.customer_state;
