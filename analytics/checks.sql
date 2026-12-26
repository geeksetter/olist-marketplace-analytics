-- Read-only reconciliation. Every row must have passed=true after loading Olist.
WITH checks(check_name, actual, expected) AS (
    SELECT 'source_orders_present', (count(*) > 0)::integer::numeric, 1::numeric FROM core.orders
    UNION ALL SELECT 'order_view_rows', count(*), (SELECT count(*) FROM core.orders) FROM analytics.order_facts
    UNION ALL SELECT 'order_view_unique_keys', count(DISTINCT order_id), count(*) FROM analytics.order_facts
    UNION ALL SELECT 'item_view_rows', count(*), (SELECT count(*) FROM core.order_items) FROM analytics.item_facts
    UNION ALL SELECT 'item_view_unique_keys', count(DISTINCT (order_id, order_item_id)), count(*) FROM analytics.item_facts
    UNION ALL SELECT 'item_sales_at_order_grain', coalesce(sum(item_sales_brl), 0), (SELECT coalesce(sum(price), 0) FROM core.order_items)
        FROM analytics.order_facts
    UNION ALL SELECT 'freight_at_order_grain', coalesce(sum(freight_brl), 0), (SELECT coalesce(sum(freight_value), 0) FROM core.order_items)
        FROM analytics.order_facts
    UNION ALL SELECT 'payments_at_order_grain', coalesce(sum(paid_brl), 0), (SELECT coalesce(sum(payment_value), 0) FROM core.order_payments)
        FROM analytics.order_facts
    UNION ALL SELECT 'payment_rows_preserved', coalesce(sum(payment_count), 0), (SELECT count(*) FROM core.order_payments)
        FROM analytics.order_facts
    UNION ALL SELECT 'review_rows_preserved', coalesce(sum(review_count), 0), (SELECT count(*) FROM core.order_reviews)
        FROM analytics.order_facts
    UNION ALL SELECT 'one_selected_review_per_reviewed_order', count(latest_review_score),
        (SELECT count(DISTINCT order_id) FROM core.order_reviews) FROM analytics.order_facts
    UNION ALL SELECT 'category_unique_order_keys', count(DISTINCT (order_id, category_key)), count(*) FROM analytics.order_category_facts
    UNION ALL SELECT 'category_sales_add_up', coalesce(sum(item_sales_brl), 0), (SELECT coalesce(sum(price), 0) FROM core.order_items)
        FROM analytics.order_category_facts
    UNION ALL SELECT 'category_freight_adds_up', coalesce(sum(freight_brl), 0), (SELECT coalesce(sum(freight_value), 0) FROM core.order_items)
        FROM analytics.order_category_facts
    UNION ALL SELECT 'category_rows_match_positions', coalesce(sum(item_count), 0), (SELECT count(*) FROM core.order_items)
        FROM analytics.order_category_facts
    UNION ALL SELECT 'reserved_category_key_collisions', count(*), 0 FROM core.products WHERE product_category_name = '__unknown__'
    UNION ALL SELECT 'completed_sale_orders', count(*),
        (SELECT count(*) FROM core.orders o WHERE o.order_status='delivered'
         AND EXISTS (SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id))
        FROM analytics.order_facts WHERE is_completed_sale
    UNION ALL SELECT 'customer_history_unique_people', count(*), count(DISTINCT customer_unique_id) FROM analytics.customer_history
    UNION ALL SELECT 'customer_history_first_purchase_mismatches', count(*), 0
        FROM analytics.customer_history h FULL JOIN (
            SELECT c.customer_unique_id, min(o.order_purchase_timestamp) AS first_purchase
            FROM core.orders o JOIN core.customers c USING (customer_id)
            WHERE o.order_status='delivered' AND EXISTS (SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id)
            GROUP BY c.customer_unique_id
        ) raw USING (customer_unique_id)
        WHERE h.first_purchase_timestamp IS DISTINCT FROM raw.first_purchase
    UNION ALL SELECT 'latest_review_selection_mismatches', count(*), 0
        FROM analytics.order_facts f JOIN (
            SELECT DISTINCT ON (order_id) order_id, review_id, review_score FROM core.order_reviews
            ORDER BY order_id, review_answer_timestamp DESC, review_creation_date DESC, review_id DESC
        ) raw USING (order_id)
        WHERE f.latest_review_id IS DISTINCT FROM raw.review_id OR f.latest_review_score IS DISTINCT FROM raw.review_score
    UNION ALL SELECT 'late_order_count', count(*),
        (SELECT count(*) FROM core.orders o WHERE o.order_status='delivered'
         AND EXISTS (SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id)
         AND o.order_delivered_customer_date >= o.order_purchase_timestamp
         AND o.order_delivered_customer_date::date > o.order_estimated_delivery_date::date)
        FROM analytics.order_facts WHERE is_completed_sale AND delivery_late
)
SELECT check_name, actual, expected, actual IS NOT DISTINCT FROM expected AS passed
FROM checks ORDER BY check_name;
