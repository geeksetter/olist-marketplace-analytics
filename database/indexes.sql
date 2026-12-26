-- Create after the initial bulk load, or immediately after schema.sql on an empty DB.
-- PK/UNIQUE already index all order_id foreign keys and orders.customer_id.
BEGIN;
CREATE INDEX IF NOT EXISTS customers_unique_id_idx
    ON core.customers (customer_unique_id);
CREATE INDEX IF NOT EXISTS orders_purchase_timestamp_idx
    ON core.orders (order_purchase_timestamp);
CREATE INDEX IF NOT EXISTS order_items_product_id_idx
    ON core.order_items (product_id);
CREATE INDEX IF NOT EXISTS order_items_seller_id_idx
    ON core.order_items (seller_id);
CREATE INDEX IF NOT EXISTS products_category_name_idx
    ON core.products (product_category_name);
COMMIT;

-- Indexes are initial candidates, not proof of faster queries.
-- Confirm their use with EXPLAIN (ANALYZE, BUFFERS) on actual analytics queries.
-- Low-cardinality status/state indexes are intentionally not added by default.
