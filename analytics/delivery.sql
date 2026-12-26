-- name: summary
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
)
SELECT count(*) AS orders, count(delivery_days) AS duration_observed_orders,
       count(*) FILTER (WHERE delivery_date_missing) AS missing_delivery_date_orders,
       count(*) FILTER (WHERE delivery_date_invalid) AS invalid_delivery_date_orders,
       round(avg(delivery_days), 3) AS average_delivery_days,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY delivery_days))::numeric, 3) AS median_delivery_days,
       count(delivery_late) AS lateness_observed_orders,
       count(*) FILTER (WHERE delivery_late) AS late_orders,
       round(count(*) FILTER (WHERE delivery_late)::numeric / nullif(count(delivery_late), 0), 6) AS late_delivery_rate,
       count(latest_review_score) AS reviewed_orders,
       round(count(latest_review_score)::numeric / nullif(count(*), 0), 6) AS review_coverage_rate,
       round(avg(latest_review_score), 3) AS average_latest_review_score
FROM selected;

-- name: by_region
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
)
SELECT customer_state, count(*) AS orders, count(delivery_days) AS duration_observed_orders,
       round(avg(delivery_days), 3) AS average_delivery_days,
       count(delivery_late) AS lateness_observed_orders,
       count(*) FILTER (WHERE delivery_late) AS late_orders,
       round(count(*) FILTER (WHERE delivery_late)::numeric / nullif(count(delivery_late), 0), 6) AS late_delivery_rate,
       count(latest_review_score) AS reviewed_orders,
       round(avg(latest_review_score), 3) AS average_latest_review_score
FROM selected GROUP BY customer_state ORDER BY late_delivery_rate DESC NULLS LAST, customer_state;

-- name: reviews_by_delivery_status
WITH selected AS (
    SELECT * FROM analytics.filtered_orders(CAST(:start_at AS timestamp), CAST(:end_at AS timestamp), :category, :state)
), grouped AS (
    SELECT CASE WHEN delivery_date_missing THEN 'delivery_time_missing'
                WHEN delivery_date_invalid THEN 'delivery_time_invalid'
                WHEN delivery_late THEN 'late' ELSE 'on_time' END AS delivery_group,
           count(*) AS orders, count(latest_review_score) AS reviewed_orders,
           round(avg(latest_review_score), 3) AS average_latest_review_score,
           round(avg(delivery_days), 3) AS average_delivery_days
    FROM selected GROUP BY 1
), labels(delivery_group) AS (
    VALUES ('on_time'), ('late'), ('delivery_time_missing'), ('delivery_time_invalid')
)
SELECT l.delivery_group, coalesce(g.orders, 0) AS orders, coalesce(g.reviewed_orders, 0) AS reviewed_orders,
       g.average_latest_review_score, g.average_delivery_days
FROM labels l LEFT JOIN grouped g USING (delivery_group) ORDER BY l.delivery_group;
