-- Independent raw-source checks: no analytics views in these calculations.
-- name: delivery_raw
WITH reviews AS (
    SELECT DISTINCT ON(order_id) order_id,review_score,review_answer_timestamp FROM core.order_reviews
    ORDER BY order_id,review_answer_timestamp DESC,review_creation_date DESC,review_id DESC
), sample AS (
    SELECT o.*,r.review_score,r.review_answer_timestamp,
           o.order_delivered_customer_date::date>o.order_estimated_delivery_date::date AS late
    FROM core.orders o JOIN reviews r USING(order_id)
    WHERE o.order_status='delivered' AND EXISTS(SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id)
      AND o.order_purchase_timestamp>=:stable_start AND o.order_purchase_timestamp<:stable_end
      AND o.order_delivered_customer_date>=o.order_purchase_timestamp AND o.order_estimated_delivery_date IS NOT NULL
)
SELECT late,count(*) AS orders,sum(review_score) AS score_sum,count(*) FILTER(WHERE review_score<=2) AS low_scores,
       count(*) FILTER(WHERE review_answer_timestamp<order_delivered_customer_date) AS before_receipt_reviews
FROM sample GROUP BY late ORDER BY late;

-- name: retention_raw
WITH eligible_orders AS MATERIALIZED (
    SELECT o.order_id,c.customer_unique_id,o.order_purchase_timestamp AS at
    FROM core.orders o JOIN core.customers c USING(customer_id)
    WHERE o.order_status='delivered' AND EXISTS(SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id)
), firsts AS (
    SELECT DISTINCT ON(customer_unique_id) * FROM eligible_orders ORDER BY customer_unique_id,at,order_id
), people AS (
    SELECT f.customer_unique_id, count(n.order_id)>0 AS repeated_90,
           coalesce(bool_or(n.at::date>f.at::date),false) AS after_day0
    FROM firsts f LEFT JOIN eligible_orders n ON n.customer_unique_id=f.customer_unique_id
         AND n.order_id<>f.order_id AND n.at>=f.at AND n.at<f.at+interval '90 days'
    WHERE f.at>=:cohort_start AND f.at+interval '90 days'<=:observation_end
    GROUP BY f.customer_unique_id
)
SELECT count(*) AS people,count(*) FILTER(WHERE repeated_90) AS repeaters_90,
       count(*) FILTER(WHERE after_day0) AS after_day0_repeaters FROM people;

-- name: paired_sales_raw
SELECT extract(year FROM o.order_purchase_timestamp)::int AS year,
       count(DISTINCT o.order_id) AS orders,sum(i.price) AS item_sales_brl,count(*) AS items
FROM core.orders o JOIN core.order_items i USING(order_id)
WHERE o.order_status='delivered'
 AND ((o.order_purchase_timestamp>='2017-02-01' AND o.order_purchase_timestamp<'2017-08-01')
   OR (o.order_purchase_timestamp>='2018-02-01' AND o.order_purchase_timestamp<'2018-08-01'))
GROUP BY 1 ORDER BY 1;

-- name: boundary_cases
WITH cases(label,t0,t1,expected_repeat,expected_mature) AS (VALUES
 ('same_instant','2018-02-01 12:00'::timestamp,'2018-02-01 12:00'::timestamp,true,true),
 ('exactly_90_days','2018-02-01 12:00'::timestamp,'2018-05-02 12:00'::timestamp,false,true),
 ('inside_90_days','2018-02-01 12:00'::timestamp,'2018-05-02 11:59:59'::timestamp,true,true),
 ('end_at_observation_boundary','2018-05-03 00:00'::timestamp,'2018-05-04 00:00'::timestamp,true,true),
 ('incomplete_by_second','2018-05-03 00:00:01'::timestamp,'2018-05-04 00:00'::timestamp,true,false)
)
SELECT label,(t1>=t0 AND t1<t0+interval '90 days')=expected_repeat
 AND (t0+interval '90 days'<=timestamp '2018-08-01')=expected_mature AS passed FROM cases;
