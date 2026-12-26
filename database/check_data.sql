-- Read-only reconciliation against docs/source_profile.json; these are not KPI definitions.
SELECT 'customers' AS table_name, count(*) AS rows FROM core.customers
UNION ALL SELECT 'orders', count(*) FROM core.orders
UNION ALL SELECT 'order_items', count(*) FROM core.order_items
UNION ALL SELECT 'products', count(*) FROM core.products
UNION ALL SELECT 'sellers', count(*) FROM core.sellers
UNION ALL SELECT 'order_payments', count(*) FROM core.order_payments
UNION ALL SELECT 'order_reviews', count(*) FROM core.order_reviews;

SELECT count(DISTINCT customer_unique_id) AS distinct_people FROM core.customers;
SELECT sum(price) AS all_item_prices_brl, sum(freight_value) AS all_item_freight_brl
FROM core.order_items;
SELECT sum(payment_value) AS all_payment_values_brl FROM core.order_payments;

SELECT 'orders_without_items' AS check_name, count(*) AS rows
FROM core.orders o WHERE NOT EXISTS (SELECT 1 FROM core.order_items i WHERE i.order_id = o.order_id)
UNION ALL
SELECT 'orders_without_payments', count(*) FROM core.orders o
WHERE NOT EXISTS (SELECT 1 FROM core.order_payments p WHERE p.order_id = o.order_id)
UNION ALL
SELECT 'orders_without_reviews', count(*) FROM core.orders o
WHERE NOT EXISTS (SELECT 1 FROM core.order_reviews r WHERE r.order_id = o.order_id)
UNION ALL
SELECT 'carrier_before_approval', count(*) FROM core.orders
WHERE order_delivered_carrier_date < order_approved_at
UNION ALL
SELECT 'customer_delivery_before_carrier', count(*) FROM core.orders
WHERE order_delivered_customer_date < order_delivered_carrier_date
UNION ALL
SELECT 'delivered_without_delivery_date', count(*) FROM core.orders
WHERE order_status = 'delivered' AND order_delivered_customer_date IS NULL;

SELECT count(*) AS repeated_review_ids, coalesce(sum(n - 1), 0) AS extra_review_id_rows
FROM (SELECT review_id, count(*) n FROM core.order_reviews GROUP BY review_id HAVING count(*) > 1) d;
