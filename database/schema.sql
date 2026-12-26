-- Marketplace Analytics: checked against all seven Olist v2 source CSVs.
-- Run once on an empty target database. No source rows are deleted or changed.
-- Repeated execution intentionally fails; changes require an explicit migration.
BEGIN;

CREATE SCHEMA core;
CREATE SCHEMA analytics;

COMMENT ON SCHEMA core IS 'Типизированные исходные данные Olist; сохраняется детализация CSV.';
COMMENT ON SCHEMA analytics IS 'Будущие аналитические представления; метрики создаются отдельным этапом.';

CREATE TABLE core.customers (
    customer_id              varchar(32) PRIMARY KEY,
    customer_unique_id       varchar(32) NOT NULL,
    customer_zip_code_prefix varchar(5) NOT NULL,
    customer_city            text NOT NULL,
    customer_state           varchar(2) NOT NULL,
    CONSTRAINT customers_id_format CHECK (customer_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT customers_person_format CHECK (customer_unique_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT customers_zip_format CHECK (customer_zip_code_prefix ~ '^[0-9]{5}$'),
    CONSTRAINT customers_city_not_blank CHECK (btrim(customer_city) <> ''),
    CONSTRAINT customers_state_format CHECK (customer_state ~ '^[A-Z]{2}$')
);

CREATE TABLE core.products (
    product_id                 varchar(32) PRIMARY KEY,
    product_category_name      text,
    product_name_lenght         integer,
    product_description_lenght  integer,
    product_photos_qty         integer,
    product_weight_g           integer,
    product_length_cm          integer,
    product_height_cm          integer,
    product_width_cm           integer,
    CONSTRAINT products_id_format CHECK (product_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT products_name_length_nonnegative CHECK (product_name_lenght >= 0),
    CONSTRAINT products_description_length_nonnegative CHECK (product_description_lenght >= 0),
    CONSTRAINT products_photos_nonnegative CHECK (product_photos_qty >= 0),
    CONSTRAINT products_weight_nonnegative CHECK (product_weight_g >= 0),
    CONSTRAINT products_length_nonnegative CHECK (product_length_cm >= 0),
    CONSTRAINT products_height_nonnegative CHECK (product_height_cm >= 0),
    CONSTRAINT products_width_nonnegative CHECK (product_width_cm >= 0)
);

CREATE TABLE core.sellers (
    seller_id              varchar(32) PRIMARY KEY,
    seller_zip_code_prefix varchar(5) NOT NULL,
    seller_city            text NOT NULL,
    seller_state           varchar(2) NOT NULL,
    CONSTRAINT sellers_id_format CHECK (seller_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT sellers_zip_format CHECK (seller_zip_code_prefix ~ '^[0-9]{5}$'),
    CONSTRAINT sellers_city_not_blank CHECK (btrim(seller_city) <> ''),
    CONSTRAINT sellers_state_format CHECK (seller_state ~ '^[A-Z]{2}$')
);

CREATE TABLE core.orders (
    order_id                      varchar(32) PRIMARY KEY,
    customer_id                   varchar(32) NOT NULL,
    order_status                  text NOT NULL,
    order_purchase_timestamp      timestamp without time zone NOT NULL,
    order_approved_at             timestamp without time zone,
    order_delivered_carrier_date  timestamp without time zone,
    order_delivered_customer_date timestamp without time zone,
    order_estimated_delivery_date timestamp without time zone NOT NULL,
    CONSTRAINT orders_id_format CHECK (order_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT orders_customer_unique UNIQUE (customer_id),
    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)
        REFERENCES core.customers (customer_id),
    CONSTRAINT orders_status_not_blank CHECK (btrim(order_status) <> '')
);

CREATE TABLE core.order_items (
    order_id            varchar(32) NOT NULL,
    order_item_id       integer NOT NULL,
    product_id          varchar(32) NOT NULL,
    seller_id           varchar(32) NOT NULL,
    shipping_limit_date timestamp without time zone NOT NULL,
    price               numeric(12,2) NOT NULL,
    freight_value       numeric(12,2) NOT NULL,
    CONSTRAINT order_items_pk PRIMARY KEY (order_id, order_item_id),
    CONSTRAINT order_items_order_fk FOREIGN KEY (order_id) REFERENCES core.orders (order_id),
    CONSTRAINT order_items_product_fk FOREIGN KEY (product_id) REFERENCES core.products (product_id),
    CONSTRAINT order_items_seller_fk FOREIGN KEY (seller_id) REFERENCES core.sellers (seller_id),
    CONSTRAINT order_items_sequence_positive CHECK (order_item_id > 0),
    CONSTRAINT order_items_price_valid CHECK (price >= 0 AND price <> 'NaN'::numeric),
    CONSTRAINT order_items_freight_valid CHECK (freight_value >= 0 AND freight_value <> 'NaN'::numeric)
);

CREATE TABLE core.order_payments (
    order_id             varchar(32) NOT NULL,
    payment_sequential   integer NOT NULL,
    payment_type         text NOT NULL,
    payment_installments integer NOT NULL,
    payment_value        numeric(12,2) NOT NULL,
    CONSTRAINT order_payments_pk PRIMARY KEY (order_id, payment_sequential),
    CONSTRAINT order_payments_order_fk FOREIGN KEY (order_id) REFERENCES core.orders (order_id),
    CONSTRAINT order_payments_sequence_positive CHECK (payment_sequential > 0),
    CONSTRAINT order_payments_type_not_blank CHECK (btrim(payment_type) <> ''),
    -- Two actual source rows have zero installments: do not silently reject them.
    CONSTRAINT order_payments_installments_nonnegative CHECK (payment_installments >= 0),
    CONSTRAINT order_payments_value_valid CHECK (payment_value >= 0 AND payment_value <> 'NaN'::numeric)
);

CREATE TABLE core.order_reviews (
    review_id               varchar(32) NOT NULL,
    order_id                varchar(32) NOT NULL,
    review_score            smallint NOT NULL,
    review_comment_title    text,
    review_comment_message  text,
    review_creation_date    timestamp without time zone NOT NULL,
    review_answer_timestamp timestamp without time zone NOT NULL,
    -- Neither review_id nor order_id is unique by itself in the actual source.
    CONSTRAINT order_reviews_pk PRIMARY KEY (order_id, review_id),
    CONSTRAINT order_reviews_order_fk FOREIGN KEY (order_id) REFERENCES core.orders (order_id),
    CONSTRAINT order_reviews_id_format CHECK (review_id ~ '^[0-9a-f]{32}$'),
    CONSTRAINT order_reviews_score_range CHECK (review_score BETWEEN 1 AND 5)
);

COMMENT ON TABLE core.customers IS 'Одна запись покупателя в контексте заказа; не один уникальный человек.';
COMMENT ON COLUMN core.customers.customer_unique_id IS 'Идентификатор человека для объединения его заказов; намеренно не UNIQUE.';
COMMENT ON TABLE core.orders IS 'Одна строка на заказ, в том числе без товаров, оплаты или отзывов.';
COMMENT ON CONSTRAINT orders_customer_unique ON core.orders IS 'Контракт Olist v2: customer_id выдаётся отдельно для каждого заказа; это не ограничение на повторные покупки человека.';
COMMENT ON TABLE core.order_items IS 'Одна товарная позиция: ключ (order_id, order_item_id), не product_id.';
COMMENT ON COLUMN core.order_items.price IS 'Стоимость товара в BRL; не доход и не прибыль платформы.';
COMMENT ON COLUMN core.order_items.freight_value IS 'Стоимость доставки этой позиции в BRL.';
COMMENT ON TABLE core.order_payments IS 'Одна платёжная запись заказа, не один платёж на заказ и не отдельный взнос рассрочки.';
COMMENT ON COLUMN core.order_payments.payment_value IS 'Сумма платёжной записи в BRL; не умножать на payment_installments.';
COMMENT ON TABLE core.order_reviews IS 'Одна исходная запись отзыва для заказа; ключ (order_id, review_id).';
COMMENT ON COLUMN core.order_reviews.review_answer_timestamp IS 'Момент заполнения/отправки отзыва покупателем, не ответ продавца.';
COMMENT ON COLUMN core.products.product_name_lenght IS 'Длина названия; исходное написание lenght сохранено для прямой загрузки CSV.';
COMMENT ON COLUMN core.products.product_description_lenght IS 'Длина описания; исходное написание lenght сохранено.';

-- Chronological/status consistency is checked separately, not enforced here:
-- real source contains anomalous and missing logistics timestamps.
-- Status and payment vocabularies are kept as text to allow documented new values.
-- FK deletion behavior is default NO ACTION; no cascading data loss.
COMMIT;
