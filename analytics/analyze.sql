-- Run as table owner after a large ETL load so initial analytics plans use real statistics.
-- Changes only planner statistics, not source rows or table definitions.
ANALYZE core.customers;
ANALYZE core.products;
ANALYZE core.sellers;
ANALYZE core.orders;
ANALYZE core.order_items;
ANALYZE core.order_payments;
ANALYZE core.order_reviews;
