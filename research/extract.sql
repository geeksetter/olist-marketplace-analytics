-- All SELECTs run in one REPEATABLE READ, READ ONLY snapshot.
-- name: schema
SELECT table_schema, table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema IN ('core','analytics')
ORDER BY table_schema, table_name, ordinal_position;

-- name: coverage
SELECT * FROM analytics.source_coverage;

-- name: orders
WITH ranked_categories AS (
    SELECT *, count(*) OVER (PARTITION BY order_id) AS category_count,
           row_number() OVER (PARTITION BY order_id ORDER BY item_sales_brl DESC, category_key) AS rn
    FROM analytics.order_category_facts
)
SELECT f.order_id, f.customer_unique_id, f.customer_state, f.order_status,
       f.order_purchase_timestamp, f.purchase_date, f.purchase_month,
       f.item_count, f.item_sales_brl, f.is_completed_sale,
       f.order_delivered_customer_date, f.order_estimated_delivery_date,
       f.delivery_duration_valid, f.delivery_days, f.delivery_late, f.late_calendar_days,
       f.review_count, f.latest_review_score, f.latest_review_answer_timestamp,
       c.category_key AS primary_category, coalesce(c.category_count, 0) AS category_count
FROM analytics.order_facts f LEFT JOIN ranked_categories c ON c.order_id=f.order_id AND c.rn=1
WHERE f.order_purchase_timestamp >= :source_start AND f.order_purchase_timestamp < :source_end
ORDER BY f.order_purchase_timestamp, f.order_id;

-- name: cohorts
WITH sales AS MATERIALIZED (
    SELECT order_id, customer_unique_id, customer_state, order_purchase_timestamp,
           item_sales_brl, item_count FROM analytics.order_facts WHERE is_completed_sale
), first_orders AS (
    SELECT DISTINCT ON (customer_unique_id) * FROM sales
    ORDER BY customer_unique_id, order_purchase_timestamp, order_id
), ranked_categories AS (
    SELECT order_id, category_key, count(*) OVER (PARTITION BY order_id) AS category_count,
           row_number() OVER (PARTITION BY order_id ORDER BY item_sales_brl DESC, category_key) AS rn
    FROM analytics.order_category_facts
), indexed AS (
    SELECT f.*, c.category_key AS index_category, c.category_count AS index_category_count
    FROM first_orders f JOIN ranked_categories c ON c.order_id=f.order_id AND c.rn=1
)
SELECT f.customer_unique_id, f.order_id AS index_order_id,
       f.order_purchase_timestamp AS index_at, f.customer_state, f.index_category,
       f.index_category_count, f.item_sales_brl AS index_sales_brl, f.item_count AS index_items,
       f.order_purchase_timestamp >= :cohort_start AS start_eligible,
       f.order_purchase_timestamp + make_interval(days => :window_days) <= :observation_end AS mature_90,
       f.order_purchase_timestamp + make_interval(days => :sensitivity_days) <= :observation_end AS mature_120,
       count(n.order_id) FILTER (WHERE n.order_purchase_timestamp < f.order_purchase_timestamp + make_interval(days => :window_days)) AS repeat_orders_90,
       coalesce(bool_or(n.order_purchase_timestamp < f.order_purchase_timestamp + make_interval(days => :window_days)
               AND n.order_purchase_timestamp::date > f.order_purchase_timestamp::date),false) AS repeat_90_after_day0,
       coalesce(bool_or(n.order_purchase_timestamp < f.order_purchase_timestamp + make_interval(days => :window_days)
               AND EXISTS (SELECT 1 FROM analytics.order_category_facts c WHERE c.order_id=n.order_id AND c.category_key=f.index_category)),false) AS same_category_90,
       count(n.order_id) AS repeat_orders_120
FROM indexed f LEFT JOIN sales n ON n.customer_unique_id=f.customer_unique_id AND n.order_id<>f.order_id
    AND n.order_purchase_timestamp >= f.order_purchase_timestamp
    AND n.order_purchase_timestamp < f.order_purchase_timestamp + make_interval(days => :sensitivity_days)
GROUP BY f.customer_unique_id, f.order_id, f.order_purchase_timestamp, f.customer_state,
         f.index_category, f.index_category_count, f.item_sales_brl, f.item_count
ORDER BY f.customer_unique_id;

-- name: monthly
WITH months AS (
    SELECT generate_series(date_trunc('month',CAST(:source_start AS timestamp)),
      date_trunc('month',CAST(:source_end AS timestamp)-interval '1 microsecond'),interval '1 month')::date AS month
), actual AS (
    SELECT purchase_month AS month, count(*) AS source_orders, count(DISTINCT purchase_date) AS observed_days,
      min(purchase_date) AS first_observed_day, max(purchase_date) AS last_observed_day,
      count(*) FILTER(WHERE is_completed_sale) AS orders,
      coalesce(sum(item_sales_brl) FILTER(WHERE is_completed_sale),0) AS item_sales_brl,
      coalesce(sum(item_count) FILTER(WHERE is_completed_sale),0) AS items,
      count(*) FILTER(WHERE order_status='canceled') AS canceled,
      count(*) FILTER(WHERE order_status='unavailable') AS unavailable
    FROM analytics.order_facts GROUP BY purchase_month
)
SELECT m.month, coalesce(a.source_orders,0) AS source_orders, coalesce(a.observed_days,0) AS observed_days,
  extract(day FROM(m.month+interval '1 month'-interval '1 day'))::int AS calendar_days,
  a.first_observed_day, a.last_observed_day, coalesce(a.orders,0) AS orders,
  coalesce(a.item_sales_brl,0) AS item_sales_brl, coalesce(a.items,0) AS items,
  coalesce(a.canceled,0) AS canceled, coalesce(a.unavailable,0) AS unavailable
FROM months m LEFT JOIN actual a USING(month) ORDER BY m.month;

-- name: daily
SELECT purchase_date, count(*) AS source_orders, count(*) FILTER(WHERE is_completed_sale) AS orders,
  coalesce(sum(item_sales_brl) FILTER(WHERE is_completed_sale),0) AS item_sales_brl,
  count(*) FILTER(WHERE order_status='canceled') AS canceled
FROM analytics.order_facts
WHERE order_purchase_timestamp >= :stable_start AND order_purchase_timestamp < :source_end
GROUP BY purchase_date ORDER BY purchase_date;

-- name: raw_controls
SELECT count(DISTINCT o.order_id) AS orders, count(DISTINCT c.customer_unique_id) AS people,
       count(*) AS items, sum(i.price) AS item_sales_brl
FROM core.orders o JOIN core.customers c USING(customer_id) JOIN core.order_items i USING(order_id)
WHERE o.order_status='delivered';
