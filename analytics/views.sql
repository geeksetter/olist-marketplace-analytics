-- Apply after database/schema.sql and ETL. Safe to reapply with the same contract.
BEGIN;

CREATE OR REPLACE VIEW analytics.order_facts AS
WITH items AS (
    SELECT order_id, count(*) AS item_count,
           sum(price) AS item_sales_brl, sum(freight_value) AS freight_brl
    FROM core.order_items GROUP BY order_id
), payments AS (
    SELECT order_id, count(*) AS payment_count, sum(payment_value) AS paid_brl
    FROM core.order_payments GROUP BY order_id
), reviews_ranked AS (
    SELECT order_id, review_id, review_score, review_answer_timestamp,
           count(*) OVER (PARTITION BY order_id) AS review_count,
           row_number() OVER (PARTITION BY order_id
               ORDER BY review_answer_timestamp DESC, review_creation_date DESC, review_id DESC) AS rn
    FROM core.order_reviews
)
SELECT o.order_id, o.customer_id, c.customer_unique_id, c.customer_state, c.customer_city,
       o.order_status, o.order_purchase_timestamp,
       o.order_purchase_timestamp::date AS purchase_date,
       date_trunc('month', o.order_purchase_timestamp)::date AS purchase_month,
       coalesce(i.item_count, 0::bigint) AS item_count,
       i.item_sales_brl, i.freight_brl, i.item_sales_brl + i.freight_brl AS items_with_freight_brl,
       coalesce(p.payment_count, 0::bigint) AS payment_count, p.paid_brl,
       coalesce(r.review_count, 0::bigint) AS review_count,
       r.review_id AS latest_review_id, r.review_score AS latest_review_score,
       r.review_answer_timestamp AS latest_review_answer_timestamp,
       o.order_approved_at, o.order_delivered_carrier_date,
       o.order_delivered_customer_date, o.order_estimated_delivery_date,
       (o.order_status = 'delivered' AND coalesce(i.item_count, 0) > 0) AS is_completed_sale,
       (o.order_delivered_customer_date IS NOT NULL AND
        o.order_delivered_customer_date >= o.order_purchase_timestamp) AS delivery_duration_valid,
       CASE WHEN o.order_delivered_customer_date >= o.order_purchase_timestamp
            THEN extract(epoch FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400::numeric
       END AS delivery_days,
       CASE WHEN o.order_delivered_customer_date >= o.order_purchase_timestamp
            THEN o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date
       END AS delivery_late,
       CASE WHEN o.order_delivered_customer_date >= o.order_purchase_timestamp
            THEN greatest(o.order_delivered_customer_date::date - o.order_estimated_delivery_date::date, 0)
       END AS late_calendar_days,
       coalesce(o.order_delivered_carrier_date < o.order_approved_at, false) AS carrier_before_approval,
       coalesce(o.order_delivered_customer_date < o.order_delivered_carrier_date, false) AS customer_before_carrier
FROM core.orders o
JOIN core.customers c ON c.customer_id = o.customer_id
LEFT JOIN items i ON i.order_id = o.order_id
LEFT JOIN payments p ON p.order_id = o.order_id
LEFT JOIN reviews_ranked r ON r.order_id = o.order_id AND r.rn = 1;

CREATE OR REPLACE VIEW analytics.item_facts AS
SELECT i.order_id, i.order_item_id, i.product_id, i.seller_id,
       c.customer_unique_id, c.customer_state,
       o.order_status, o.order_purchase_timestamp,
       date_trunc('month', o.order_purchase_timestamp)::date AS purchase_month,
       p.product_category_name,
       coalesce(p.product_category_name, '__unknown__') AS category_key,
       s.seller_state, i.shipping_limit_date,
       i.price AS item_sales_brl, i.freight_value AS freight_brl
FROM core.order_items i
JOIN core.orders o ON o.order_id = i.order_id
JOIN core.customers c ON c.customer_id = o.customer_id
JOIN core.products p ON p.product_id = i.product_id
JOIN core.sellers s ON s.seller_id = i.seller_id;

CREATE OR REPLACE VIEW analytics.order_category_facts AS
SELECT order_id, category_key, product_category_name,
       count(*) AS item_count, sum(item_sales_brl) AS item_sales_brl,
       sum(freight_brl) AS freight_brl
FROM analytics.item_facts
GROUP BY order_id, category_key, product_category_name;

CREATE OR REPLACE VIEW analytics.customer_history AS
SELECT customer_unique_id,
       min(order_purchase_timestamp) AS first_purchase_timestamp,
       max(order_purchase_timestamp) AS last_purchase_timestamp,
       count(*) AS historical_order_count
FROM analytics.order_facts
WHERE is_completed_sale
GROUP BY customer_unique_id;

CREATE OR REPLACE VIEW analytics.source_coverage AS
SELECT count(*) AS source_orders,
       min(order_purchase_timestamp) AS min_purchase_timestamp,
       max(order_purchase_timestamp) AS max_purchase_timestamp,
       min(order_purchase_timestamp)::date AS min_purchase_date,
       max(order_purchase_timestamp)::date AS max_purchase_date
FROM core.orders;

-- A single filtering contract, one row per matching order. Money is selected-item money.
CREATE OR REPLACE FUNCTION analytics.filtered_orders(
    p_start_at timestamp without time zone,
    p_end_at timestamp without time zone,
    p_category_key text DEFAULT NULL,
    p_customer_state text DEFAULT NULL
) RETURNS TABLE (
    order_id varchar(32), customer_unique_id varchar(32), customer_state varchar(2),
    order_purchase_timestamp timestamp without time zone,
    selected_item_count bigint, selected_item_sales_brl numeric, selected_freight_brl numeric,
    has_payment boolean, delivery_days numeric, delivery_duration_valid boolean,
    delivery_late boolean, latest_review_score smallint,
    delivery_date_missing boolean, delivery_date_invalid boolean
) LANGUAGE plpgsql STABLE AS $$
BEGIN
    IF p_start_at IS NULL OR p_end_at IS NULL OR p_start_at >= p_end_at THEN
        RAISE EXCEPTION 'Expected non-null start_at < end_at; interval is [start_at, end_at)'
            USING ERRCODE = '22023';
    END IF;
    -- Separate branches avoid a generic optional-category join on every order.
    IF p_category_key IS NULL THEN
        RETURN QUERY
        SELECT f.order_id, f.customer_unique_id, f.customer_state, f.order_purchase_timestamp,
               f.item_count, f.item_sales_brl, f.freight_brl,
               f.payment_count > 0, f.delivery_days, f.delivery_duration_valid,
               f.delivery_late, f.latest_review_score,
               f.order_delivered_customer_date IS NULL,
               coalesce(f.order_delivered_customer_date < f.order_purchase_timestamp, false)
        FROM analytics.order_facts f
        WHERE f.is_completed_sale
          AND f.order_purchase_timestamp >= p_start_at AND f.order_purchase_timestamp < p_end_at
          AND (p_customer_state IS NULL OR f.customer_state = p_customer_state);
    ELSE
        RETURN QUERY
        SELECT f.order_id, f.customer_unique_id, f.customer_state, f.order_purchase_timestamp,
               cat.item_count, cat.item_sales_brl, cat.freight_brl,
               f.payment_count > 0, f.delivery_days, f.delivery_duration_valid,
               f.delivery_late, f.latest_review_score,
               f.order_delivered_customer_date IS NULL,
               coalesce(f.order_delivered_customer_date < f.order_purchase_timestamp, false)
        FROM analytics.order_facts f
        JOIN analytics.order_category_facts cat ON cat.order_id = f.order_id
        WHERE f.is_completed_sale AND cat.category_key = p_category_key
          AND f.order_purchase_timestamp >= p_start_at AND f.order_purchase_timestamp < p_end_at
          AND (p_customer_state IS NULL OR f.customer_state = p_customer_state);
    END IF;
END;
$$;

COMMENT ON SCHEMA analytics IS 'Проверенные представления и общий фильтр; определения метрик в docs/metrics.md.';
COMMENT ON VIEW analytics.order_facts IS 'Все заказы, одна строка на order_id. Дочерние наборы агрегированы независимо.';
COMMENT ON VIEW analytics.item_facts IS 'Одна позиция. Деньги позиции аддитивны; суммы платежей здесь не копируются.';
COMMENT ON VIEW analytics.order_category_facts IS 'Одна пара заказ-категория. Деньги категорий аддитивны, уникальные заказы по категориям — нет.';
COMMENT ON VIEW analytics.customer_history IS 'Первая доставленная покупка с позициями во всём наблюдаемом наборе, до применения фильтров.';
COMMENT ON VIEW analytics.source_coverage IS 'Границы наблюдаемых дат, не доказательство полноты каждого месяца.';
COMMENT ON FUNCTION analytics.filtered_orders(timestamp, timestamp, text, text) IS
    'Интервал [start,end), один заказ на строку, стоимость только выбранных позиций; NULL category означает все категории.';
COMMIT;
