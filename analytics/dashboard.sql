-- Additional dashboard result sets. Existing metric definitions are unchanged.
-- name: metadata
SELECT * FROM analytics.source_coverage;

-- name: categories
SELECT DISTINCT category_key, product_category_name
FROM analytics.order_category_facts ORDER BY category_key;

-- name: states
SELECT DISTINCT customer_state FROM core.customers ORDER BY customer_state;

-- name: customer_frequency
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), people AS (
    SELECT customer_unique_id, count(*) AS period_orders FROM selected GROUP BY customer_unique_id
), bands AS (
    SELECT CASE WHEN period_orders = 1 THEN '1' WHEN period_orders = 2 THEN '2'
                WHEN period_orders <= 4 THEN '3–4' ELSE '5+' END AS order_band,
           CASE WHEN period_orders = 1 THEN 1 WHEN period_orders = 2 THEN 2
                WHEN period_orders <= 4 THEN 3 ELSE 4 END AS sort_order
    FROM people
), labels(order_band, sort_order) AS (
    VALUES ('1', 1), ('2', 2), ('3–4', 3), ('5+', 4)
)
SELECT l.order_band, l.sort_order, count(b.order_band) AS customers
FROM labels l LEFT JOIN bands b USING (order_band, sort_order)
GROUP BY l.order_band, l.sort_order ORDER BY l.sort_order;

-- name: product_summary
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
)
SELECT count(*) AS orders, coalesce(sum(selected_item_count), 0) AS items,
       coalesce(sum(selected_item_sales_brl), 0) AS item_sales_brl,
       round(sum(selected_item_sales_brl) / nullif(sum(selected_item_count), 0), 2) AS average_item_price_brl,
       (SELECT count(DISTINCT i.category_key) FROM analytics.item_facts i JOIN selected s USING (order_id)
        WHERE CAST(:category AS text) IS NULL OR i.category_key = :category) AS categories
FROM selected;
