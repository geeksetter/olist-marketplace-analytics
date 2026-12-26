"""Explicit contract matching database/schema.sql; do not infer types from samples."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    nullable: bool = False


@dataclass(frozen=True)
class TableSpec:
    name: str
    fields: tuple[Field, ...]
    key: tuple[str, ...]
    foreign_keys: tuple[tuple[str, str, str], ...] = ()
    unique: tuple[tuple[str, ...], ...] = ()

    @property
    def columns(self):
        return [field.name for field in self.fields]

    @property
    def filename(self):
        return f"olist_{self.name}_dataset.csv"

    @property
    def money_columns(self):
        return [field.name for field in self.fields if field.kind == "money"]


F = Field
TABLES = (
    TableSpec("customers", (
        F("customer_id", "id"), F("customer_unique_id", "id"),
        F("customer_zip_code_prefix", "zip"), F("customer_city", "text"), F("customer_state", "state"),
    ), ("customer_id",)),
    TableSpec("products", (
        F("product_id", "id"), F("product_category_name", "text", True),
        F("product_name_lenght", "nonnegative_int", True), F("product_description_lenght", "nonnegative_int", True),
        F("product_photos_qty", "nonnegative_int", True), F("product_weight_g", "nonnegative_int", True),
        F("product_length_cm", "nonnegative_int", True), F("product_height_cm", "nonnegative_int", True),
        F("product_width_cm", "nonnegative_int", True),
    ), ("product_id",)),
    TableSpec("sellers", (
        F("seller_id", "id"), F("seller_zip_code_prefix", "zip"), F("seller_city", "text"), F("seller_state", "state"),
    ), ("seller_id",)),
    TableSpec("orders", (
        F("order_id", "id"), F("customer_id", "id"), F("order_status", "text"),
        F("order_purchase_timestamp", "date"), F("order_approved_at", "date", True),
        F("order_delivered_carrier_date", "date", True), F("order_delivered_customer_date", "date", True),
        F("order_estimated_delivery_date", "date"),
    ), ("order_id",), (("customer_id", "customers", "customer_id"),), (("customer_id",),)),
    TableSpec("order_items", (
        F("order_id", "id"), F("order_item_id", "positive_int"), F("product_id", "id"),
        F("seller_id", "id"), F("shipping_limit_date", "date"), F("price", "money"), F("freight_value", "money"),
    ), ("order_id", "order_item_id"), (
        ("order_id", "orders", "order_id"), ("product_id", "products", "product_id"), ("seller_id", "sellers", "seller_id"),
    )),
    TableSpec("order_payments", (
        F("order_id", "id"), F("payment_sequential", "positive_int"), F("payment_type", "text"),
        F("payment_installments", "nonnegative_int"), F("payment_value", "money"),
    ), ("order_id", "payment_sequential"), (("order_id", "orders", "order_id"),)),
    TableSpec("order_reviews", (
        F("review_id", "id"), F("order_id", "id"), F("review_score", "score"),
        F("review_comment_title", "text", True), F("review_comment_message", "text", True),
        F("review_creation_date", "date"), F("review_answer_timestamp", "date"),
    ), ("order_id", "review_id"), (("order_id", "orders", "order_id"),)),
)
BY_NAME = {spec.name: spec for spec in TABLES}
