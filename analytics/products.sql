-- name: by_category
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), categories AS (
    SELECT i.category_key, i.product_category_name, count(*) AS items,
           count(DISTINCT i.order_id) AS orders,
           sum(i.item_sales_brl) AS item_sales_brl, sum(i.freight_brl) AS freight_brl,
           round(avg(i.item_sales_brl), 2) AS average_item_price_brl
    FROM analytics.item_facts i JOIN selected s USING (order_id)
    WHERE CAST(:category AS text) IS NULL OR i.category_key = :category
    GROUP BY i.category_key, i.product_category_name
)
SELECT *, dense_rank() OVER (ORDER BY item_sales_brl DESC) AS sales_rank,
       round(item_sales_brl / nullif(sum(item_sales_brl) OVER (), 0), 6) AS share_of_selected_item_sales
FROM categories ORDER BY item_sales_brl DESC, category_key;

-- name: monthly
WITH params AS (
    SELECT CAST(:start_at AS timestamp) AS start_at, CAST(:end_at AS timestamp) AS end_at
), selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), months AS (
    SELECT generate_series(date_trunc('month', start_at), date_trunc('month', end_at - interval '1 microsecond'),
                           interval '1 month')::date AS month FROM params
), categories AS (
    SELECT DISTINCT category_key, product_category_name FROM analytics.item_facts
    WHERE CAST(:category AS text) IS NULL OR category_key = :category
), actual AS (
    SELECT i.purchase_month AS month, i.category_key, count(*) AS items,
           count(DISTINCT i.order_id) AS orders, sum(i.item_sales_brl) AS item_sales_brl,
           round(avg(i.item_sales_brl), 2) AS average_item_price_brl
    FROM analytics.item_facts i JOIN selected s USING (order_id)
    WHERE CAST(:category AS text) IS NULL OR i.category_key = :category
    GROUP BY i.purchase_month, i.category_key
)
SELECT m.month, c.category_key, c.product_category_name,
       coalesce(a.items, 0) AS items, coalesce(a.orders, 0) AS orders,
       coalesce(a.item_sales_brl, 0) AS item_sales_brl, a.average_item_price_brl,
       p.start_at <= m.month::timestamp AND p.end_at >= m.month + interval '1 month' AS full_month_in_request,
       coalesce(sc.min_purchase_date <= m.month AND sc.max_purchase_date >=
           (m.month + interval '1 month' - interval '1 day')::date, false) AS within_observed_date_span
FROM months m CROSS JOIN categories c CROSS JOIN params p CROSS JOIN analytics.source_coverage sc
LEFT JOIN actual a ON a.month = m.month AND a.category_key = c.category_key
ORDER BY m.month, c.category_key;
