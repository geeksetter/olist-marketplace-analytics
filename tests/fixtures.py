"""Small synthetic edge cases for tests only; production evidence uses the full Olist CSVs."""

import csv

from etl.contracts import TABLES


def rows():
    c1, c2, person, product, seller, o1, o2, review = [char * 32 for char in "abf12345"]
    return {
        "customers": [dict(customer_id=cid, customer_unique_id=person, customer_zip_code_prefix="01234",
                           customer_city="sao paulo", customer_state="SP") for cid in (c1, c2)],
        "products": [dict(product_id=product, product_category_name="", product_name_lenght="10.0",
                          product_description_lenght="100", product_photos_qty="1", product_weight_g="0",
                          product_length_cm="10", product_height_cm="10", product_width_cm="10")],
        "sellers": [dict(seller_id=seller, seller_zip_code_prefix="01234", seller_city="sao paulo", seller_state="SP")],
        "orders": [dict(order_id=oid, customer_id=cid, order_status=status,
                        order_purchase_timestamp="2018-01-01 12:00:00", order_approved_at="2018-01-01 12:10:00",
                        order_delivered_carrier_date="2018-01-02 12:00:00" if status == "delivered" else "",
                        order_delivered_customer_date="2018-01-05 12:00:00" if status == "delivered" else "",
                        order_estimated_delivery_date="2018-01-10 00:00:00")
                   for oid, cid, status in [(o1, c1, "delivered"), (o2, c2, "canceled")]],
        "order_items": [dict(order_id=o1, order_item_id=str(i), product_id=product, seller_id=seller,
                             shipping_limit_date="2018-01-03 00:00:00", price=price, freight_value="1.00")
                        for i, price in [(1, "12.34"), (2, "10.00")]],
        "order_payments": [dict(order_id=o1, payment_sequential=str(i), payment_type="voucher",
                                payment_installments="0" if i == 1 else "1", payment_value=price)
                           for i, price in [(1, "12.34"), (2, "12.00")]],
        "order_reviews": [dict(review_id=review, order_id=oid, review_score="5", review_comment_title="NA",
                               review_comment_message="Отлично, товар\nполучен" if oid == o1 else "",
                               review_creation_date="2018-01-05 00:00:00", review_answer_timestamp="2018-01-06 12:00:00")
                          for oid in (o1, o2)],
    }


def write_fixture(directory, data=None):
    directory.mkdir(parents=True, exist_ok=True)
    data = data if data is not None else rows()
    for spec in TABLES:
        with (directory / spec.filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, spec.columns)
            writer.writeheader()
            writer.writerows(data[spec.name])
    return data
