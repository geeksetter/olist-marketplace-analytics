"""Hand-calculable cases: categories, repeat buyers, missing month, logistics gaps."""

from copy import deepcopy

from tests.fixtures import rows


def uid(number):
    return f"{number:032x}"


def analytics_rows():
    template = rows()
    result = {name: [] for name in template}
    for number, category in [(1, "alpha"), (2, "beta"), (3, "")]:
        result["products"].append({**template["products"][0], "product_id": uid(3000 + number), "product_category_name": category})
    result["sellers"] = [{**template["sellers"][0], "seller_id": uid(4000)}]
    # index, person, purchase date, state, status, positions, actual date, promised date
    orders = [
        (1, 1, "2018-01-05", "SP", "delivered", [(1, "5.00", "0")], "2018-01-10", "2018-01-10"),
        (2, 2, "2018-02-10", "SP", "delivered", [(1, "10.00", "1"), (2, "30.00", "2")], "2018-02-15", "2018-02-14"),
        (3, 2, "2018-02-20", "SP", "delivered", [(1, "20.00", "0")], "2018-02-25", "2018-02-25"),
        (4, 1, "2018-02-15", "RJ", "delivered", [(2, "15.00", "0")], "2018-02-20", "2018-02-20"),
        (5, 3, "2018-04-10", "SP", "delivered", [(3, "12.00", "0")], "2018-04-15", "2018-04-15"),
        (6, 4, "2018-01-20", "SP", "delivered", [(1, "3.00", "0")], "", "2018-01-30"),
        (7, 5, "2018-01-30", "SP", "canceled", [(1, "100.00", "0")], "", "2018-02-15"),
        (8, 6, "2018-01-25", "SP", "delivered", [(1, "7.00", "0")], "2018-01-24", "2018-01-30"),
        (9, 7, "2018-01-12", "SP", "delivered", [], "2018-01-18", "2018-01-20"),
    ]
    for number, person, purchased, state, status, positions, actual, estimated in orders:
        order_id, customer_id = uid(1000 + number), uid(2000 + number)
        result["customers"].append({**template["customers"][0], "customer_id": customer_id,
                                    "customer_unique_id": uid(5000 + person), "customer_state": state})
        result["orders"].append({**template["orders"][0], "order_id": order_id, "customer_id": customer_id,
            "order_status": status, "order_purchase_timestamp": purchased + " 12:00:00",
            "order_approved_at": purchased + " 12:10:00", "order_delivered_carrier_date": purchased + " 18:00:00",
            "order_delivered_customer_date": actual + " 18:00:00" if actual else "",
            "order_estimated_delivery_date": estimated + " 00:00:00"})
        for item, (product, price, freight) in enumerate(positions, 1):
            result["order_items"].append({**template["order_items"][0], "order_id": order_id,
                "order_item_id": str(item), "product_id": uid(3000 + product), "seller_id": uid(4000),
                "shipping_limit_date": purchased + " 18:00:00", "price": price, "freight_value": freight})
        if positions and number != 6:
            amounts = ["20.00", "23.00"] if number == 2 else [positions[0][1]]
            for payment, amount in enumerate(amounts, 1):
                result["order_payments"].append({**template["order_payments"][0], "order_id": order_id,
                    "payment_sequential": str(payment), "payment_value": amount})
    for index, (score, answer) in enumerate([(1, "2018-02-16"), (5, "2018-02-17")], 1):
        result["order_reviews"].append({**template["order_reviews"][0], "review_id": uid(6000 + index),
            "order_id": uid(1002), "review_score": str(score), "review_creation_date": answer + " 00:00:00",
            "review_answer_timestamp": answer + " 12:00:00"})
    return deepcopy(result)
