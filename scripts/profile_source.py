"""Read-only source profiling for schema design; never rewrites source CSV files."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd


KEYS = {
    "customers": [["customer_id"]],
    "orders": [["order_id"], ["customer_id"]],
    "order_items": [["order_id", "order_item_id"]],
    "products": [["product_id"]],
    "sellers": [["seller_id"]],
    "order_payments": [["order_id", "payment_sequential"]],
    "order_reviews": [["review_id"], ["order_id"], ["order_id", "review_id"]],
}
MONEY = {"price", "freight_value", "payment_value"}
INTEGERS = {
    "order_item_id", "payment_sequential", "payment_installments", "review_score",
    "product_name_lenght", "product_description_lenght", "product_photos_qty",
    "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm",
}
DATES = {
    "order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
    "order_delivered_customer_date", "order_estimated_delivery_date",
    "shipping_limit_date", "review_creation_date", "review_answer_timestamp",
}
RELATIONS = [
    ("orders", "customer_id", "customers", "customer_id"),
    ("order_items", "order_id", "orders", "order_id"),
    ("order_items", "product_id", "products", "product_id"),
    ("order_items", "seller_id", "sellers", "seller_id"),
    ("order_payments", "order_id", "orders", "order_id"),
    ("order_reviews", "order_id", "orders", "order_id"),
]


def profile(raw_dir):
    frames = {
        name: pd.read_csv(raw_dir / f"olist_{name}_dataset.csv", dtype=str, keep_default_na=False)
        for name in KEYS
    }
    result = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "All rows of the seven original Olist v2 CSV files, not a sample",
        "tables": {}, "relationships": [], "observations": {},
    }
    for name, frame in frames.items():
        table = {
            "file": f"olist_{name}_dataset.csv", "rows": len(frame),
            "sha256": hashlib.sha256((raw_dir / f"olist_{name}_dataset.csv").read_bytes()).hexdigest(),
            "exact_duplicate_extra_rows": int(frame.duplicated().sum()),
            "columns": {}, "candidate_keys": [],
        }
        for col in frame.columns:
            values = frame[col]
            present = values[values.ne("")]
            entry = {"null_or_empty": int(values.eq("").sum()), "distinct_nonempty": int(present.nunique()),
                     "max_characters": int(present.str.len().max()) if len(present) else 0}
            if col in MONEY | INTEGERS:
                parsed, invalid = [], 0
                for value in present:
                    try:
                        number = Decimal(value)
                        if not number.is_finite():
                            raise InvalidOperation
                        parsed.append(number)
                    except InvalidOperation:
                        invalid += 1
                entry.update({"invalid_numeric": invalid,
                              "min": str(min(parsed)) if parsed else None,
                              "max": str(max(parsed)) if parsed else None,
                              "negative": sum(x < 0 for x in parsed),
                              "zero": sum(x == 0 for x in parsed),
                              "fractional": sum(x != x.to_integral_value() for x in parsed)})
                if col in MONEY:
                    entry.update({"max_scale": max((-x.as_tuple().exponent for x in parsed), default=0),
                                  "sum": str(sum(parsed, Decimal(0)))})
            elif col in DATES:
                parsed, invalid = [], 0
                for value in present:
                    try:
                        parsed.append(datetime.fromisoformat(value))
                    except ValueError:
                        invalid += 1
                entry.update({"invalid_datetime": invalid,
                              "min": str(min(parsed)) if parsed else None,
                              "max": str(max(parsed)) if parsed else None,
                              "with_explicit_timezone": sum(x.tzinfo is not None for x in parsed)})
            if col.endswith("zip_code_prefix"):
                entry.update({"invalid_zip": int((~present.str.fullmatch(r"\d{1,5}")).sum()),
                              "needs_leading_zero": int(present.str.len().lt(5).sum())})
            if col.endswith("_id") and col not in {"order_item_id"}:
                entry["not_32_lowercase_hex"] = int((~present.str.fullmatch(r"[0-9a-f]{32}")).sum())
            if col in {"order_status", "payment_type", "customer_state", "seller_state", "review_score"}:
                entry["values"] = {str(k): int(v) for k, v in values.value_counts().items()}
            table["columns"][col] = entry
        for cols in KEYS[name]:
            table["candidate_keys"].append({
                "columns": cols, "duplicate_extra_rows": int(frame.duplicated(cols).sum()),
                "rows_in_duplicate_groups": int(frame.duplicated(cols, keep=False).sum()),
                "rows_with_empty_key": int(frame[cols].eq("").any(axis=1).sum()),
            })
        result["tables"][name] = table
    for child, fk, parent, pk in RELATIONS:
        values = frames[child][fk]
        counts = values.value_counts()
        result["relationships"].append({
            "child": child, "foreign_key": fk, "parent": parent, "parent_key": pk,
            "orphan_rows": int((values.ne("") & ~values.isin(frames[parent][pk])).sum()),
            "max_children_per_parent": int(counts.max()),
            "parents_with_no_children": int((~frames[parent][pk].isin(values)).sum()),
            "parents_with_multiple_children": int(counts.gt(1).sum()),
        })
    orders = frames["orders"]
    result["observations"]["customer_unique_id_is_not_unique"] = int(frames["customers"].duplicated(["customer_unique_id"]).sum())
    result["observations"]["order_timestamp_anomalies"] = {}
    for earlier, later in [
        ("order_purchase_timestamp", "order_approved_at"),
        ("order_approved_at", "order_delivered_carrier_date"),
        ("order_purchase_timestamp", "order_delivered_customer_date"),
        ("order_delivered_carrier_date", "order_delivered_customer_date"),
    ]:
        subset = orders[orders[earlier].ne("") & orders[later].ne("")]
        result["observations"]["order_timestamp_anomalies"][f"{later} < {earlier}"] = int((subset[later] < subset[earlier]).sum())
    delivered = orders[orders.order_status.eq("delivered")]
    result["observations"]["delivered_orders_without_customer_delivery_date"] = int(delivered.order_delivered_customer_date.eq("").sum())
    result["observations"]["nulls_by_order_status"] = {
        str(status): {col: int(group[col].eq("").sum()) for col in orders.columns if col in DATES}
        for status, group in orders.groupby("order_status")
    }
    return result


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=root / "data/raw")
    parser.add_argument("--output", type=Path, default=root / "docs/source_profile.json")
    args = parser.parse_args()
    result = profile(args.raw_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"Source profile written: {args.output}")
    for name, table in result["tables"].items():
        print(name, table["rows"], "rows;", len(table["columns"]), "columns; keys:", table["candidate_keys"])
    print("Relationships:", json.dumps(result["relationships"], ensure_ascii=False))
    print("Observations:", json.dumps({k:v for k,v in result["observations"].items() if k != "nulls_by_order_status"}, ensure_ascii=False))
