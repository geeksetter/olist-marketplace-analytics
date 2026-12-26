"""Verify actual SQL against raw core tables and hand-calculable edge cases."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from statistics import median

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import psycopg2
from sqlalchemy import text

from analytics.queries import DIRECTIONS, execute, json_value, parameters
from etl.config import Settings
from etl.load_data import run
from tests.analytics_fixtures import analytics_rows, uid
from tests.fixtures import write_fixture
from verify_etl import create_database, require, sandbox


def install(settings):
    conn = psycopg2.connect(host=settings.host, port=settings.port, dbname=settings.database, user=settings.user)
    try:
        conn.autocommit = True
        with conn.cursor() as cursor:
            cursor.execute((PROJECT / "analytics/analyze.sql").read_text())
            cursor.execute((PROJECT / "analytics/views.sql").read_text())
    finally:
        conn.close()


def query_all(connection, params):
    return {direction: execute(connection, direction, params) for direction in DIRECTIONS}


def round_to(value, places):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def check_case(connection, params):
    outputs = query_all(connection, params)
    # Independent raw baseline: only orders + customers + positions + products,
    # no joins to payments/reviews that could multiply position sums.
    raw = [dict(row._mapping) for row in connection.execute(text("""
        SELECT o.order_id, c.customer_unique_id, c.customer_state, o.order_purchase_timestamp,
               o.order_delivered_customer_date, o.order_estimated_delivery_date,
               count(*) AS items, sum(i.price) AS item_sales_brl, sum(i.freight_value) AS freight_brl
        FROM core.orders o JOIN core.customers c USING (customer_id)
        JOIN core.order_items i USING (order_id) JOIN core.products p USING (product_id)
        WHERE o.order_status='delivered'
          AND o.order_purchase_timestamp >= :start_at AND o.order_purchase_timestamp < :end_at
          AND (CAST(:state AS text) IS NULL OR c.customer_state=:state)
          AND (CAST(:category AS text) IS NULL OR coalesce(p.product_category_name,'__unknown__')=:category)
        GROUP BY o.order_id, c.customer_unique_id, c.customer_state
        ORDER BY o.order_id
    """), params)]
    first = dict(connection.exec_driver_sql("""
        SELECT c.customer_unique_id, min(o.order_purchase_timestamp)
        FROM core.orders o JOIN core.customers c USING (customer_id)
        WHERE o.order_status='delivered' AND EXISTS (SELECT 1 FROM core.order_items i WHERE i.order_id=o.order_id)
        GROUP BY c.customer_unique_id
    """).all())
    people = Counter(row["customer_unique_id"] for row in raw)
    amount = sum((row["item_sales_brl"] for row in raw), Decimal(0))
    freight = sum((row["freight_brl"] for row in raw), Decimal(0))
    summary = outputs["sales"]["summary"][0]
    require(summary["orders"] == len(raw), "Order count differs from raw baseline")
    require(summary["unique_customers"] == len(people), "Customer identity differs from raw baseline")
    require(summary["item_sales_brl"] == amount and summary["freight_brl"] == freight, "Money differs from raw positions")
    require(summary["items"] == sum(row["items"] for row in raw), "Item count differs")
    expected_aov = round_to(amount / len(raw), 2) if raw else None
    require(summary["average_order_value_brl"] == expected_aov, "AOV differs from raw baseline")
    customer = outputs["customers"]["summary"][0]
    returning = sum(first[person] < params["start_at"] for person in people)
    repeat = sum(count >= 2 for count in people.values())
    require(customer["active_customers"] == len(people), "Active customer count differs")
    require(customer["repeat_within_period_customers"] == repeat, "Within-period repeats differ")
    require(customer["returning_from_before_period_customers"] == returning, "Prior-history classification differs")
    require(customer["new_to_marketplace_customers"] == len(people) - returning, "New/returning partition differs")
    require(customer["orders"] == len(raw) and customer["item_sales_brl"] == amount, "Customer grain changes sales")
    require(sum(row["item_sales_brl"] for row in outputs["products"]["by_category"]) == amount, "Category sums change sales")
    require(sum(row["item_sales_brl"] for row in outputs["sales"]["monthly"]) == amount, "Month sums change sales")
    require(sum(row["item_sales_brl"] for row in outputs["products"]["monthly"]) == amount, "Category-month sums change sales")
    require(sum(row["orders"] for row in outputs["delivery"]["by_region"]) == len(raw), "Delivery join multiplies orders")
    require(sum(row["orders"] for row in outputs["delivery"]["reviews_by_delivery_status"]) == len(raw), "Review grouping multiplies orders")
    days, late = [], 0
    for row in raw:
        actual, purchased = row["order_delivered_customer_date"], row["order_purchase_timestamp"]
        if actual is not None and actual >= purchased:
            delta = actual - purchased
            days.append((Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / 1000000) / 86400)
            late += actual.date() > row["order_estimated_delivery_date"].date()
    delivery = outputs["delivery"]["summary"][0]
    require(delivery["duration_observed_orders"] == len(days), "Duration denominator differs")
    require(delivery["lateness_observed_orders"] == len(days) and delivery["late_orders"] == late, "Late-delivery denominator differs")
    expected_rate = round_to(Decimal(late) / len(days), 6) if days else None
    require(delivery["late_delivery_rate"] == expected_rate, "Late delivery rate differs")
    if days:
        require(delivery["average_delivery_days"] == round_to(sum(days) / len(days), 3), "Delivery mean differs")
        require(abs(delivery["median_delivery_days"] - round_to(median(days), 3)) <= Decimal("0.001"), "Delivery median differs")
    else:
        require(delivery["average_delivery_days"] is None and delivery["median_delivery_days"] is None, "Empty duration must not become zero")
    return outputs


def fixture_checks(connection):
    feb = check_case(connection, parameters("2018-02-01", "2018-03-01"))
    require(feb["sales"]["summary"][0]["item_sales_brl"] == Decimal("75"), "Manual February sales expected 75")
    require(feb["sales"]["summary"][0]["orders"] == 3, "Manual February orders expected 3")
    c = feb["customers"]["summary"][0]
    require(c["active_customers"] == 2 and c["repeat_within_period_customers"] == 1
            and c["returning_from_before_period_customers"] == 1 and c["new_to_marketplace_customers"] == 1,
            "Within-period and before-period concepts were mixed")
    cats = {row["category_key"]: row for row in feb["products"]["by_category"]}
    require(cats["alpha"]["item_sales_brl"] == 30 and cats["beta"]["item_sales_brl"] == 45, "Manual category amounts differ")
    require(sum(row["orders"] for row in cats.values()) == 4, "Category-order counts should be nonadditive: 4 versus 3")
    beta = check_case(connection, parameters("2018-02-01", "2018-03-01", "beta"))
    require(beta["sales"]["summary"][0]["item_sales_brl"] == 45, "Category filter counted the whole basket")
    require(beta["customers"]["summary"][0]["returning_from_before_period_customers"] == 1, "History was filtered by category")
    rj = check_case(connection, parameters("2018-02-01", "2018-03-01", None, "RJ"))
    require(rj["customers"]["summary"][0]["returning_from_before_period_customers"] == 1, "History was filtered by current region")
    boundary = check_case(connection, parameters("2018-02-10T12:00:00", "2018-02-20T12:00:00"))
    require(boundary["sales"]["summary"][0]["orders"] == 2 and boundary["sales"]["summary"][0]["item_sales_brl"] == 55, "Half-open boundary is wrong")
    require(all(not row["full_month_in_request"] and row["item_sales_mom_rate"] is None for row in boundary["sales"]["monthly"]), "Partial month was compared as full")
    all_time = check_case(connection, parameters("2018-01-01", "2018-05-01"))
    monthly = {str(row["month"]): row for row in all_time["sales"]["monthly"]}
    require(monthly["2018-03-01"]["orders"] == 0 and monthly["2018-03-01"]["source_orders"] == 0, "Missing March not represented")
    require(monthly["2018-04-01"]["previous_month_item_sales_brl"] == 0 and monthly["2018-04-01"]["item_sales_mom_rate"] is None,
            "LAG jumped over empty month or divided by zero")
    require(not monthly["2018-01-01"]["within_observed_date_span"] and not monthly["2018-04-01"]["within_observed_date_span"], "Observed boundary months were marked complete")
    d = all_time["delivery"]["summary"][0]
    require(d["orders"] == 7 and d["duration_observed_orders"] == 5 and d["late_orders"] == 1,
            "Logistics missing/invalid values have wrong denominator")
    require(d["average_latest_review_score"] == 5 and d["reviewed_orders"] == 1, "Multiple reviews were averaged/duplicated incorrectly")
    require(all_time["sales"]["summary"][0]["orders_without_payment"] == 1, "Missing payment was silently removed")
    unknown = check_case(connection, parameters("2018-01-01", "2018-05-01", "__unknown__"))
    require(unknown["sales"]["summary"][0]["item_sales_brl"] == 12, "Unknown category was lost")
    empty = check_case(connection, parameters("2018-03-01", "2018-04-01", "alpha"))
    require(empty["sales"]["summary"][0]["orders"] == 0 and empty["customers"]["summary"][0]["repeat_within_period_rate"] is None,
            "Empty result mishandled")
    return {"february": feb["sales"]["summary"][0], "customers": c, "categories": list(cats.values()),
            "delivery": d, "monthly": list(monthly.values())}


def verify():
    report = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(), "checks": []}
    with sandbox() as (folder, sock):
        for database in ("analytics_full", "analytics_fixture"):
            create_database(sock, database)
        raw = PROJECT / "data/raw"
        manifest = json.loads((PROJECT / "docs/source_manifest.json").read_text())
        for filename, info in manifest["files"].items():
            require(hashlib.sha256((raw / filename).read_bytes()).hexdigest() == info["sha256"], "Raw source hash differs")
        settings = Settings(str(sock), 55433, "analytics_full", "etl_check", "", raw, PROJECT / "reports/etl")
        print("Loading original Olist via existing ETL...", flush=True)
        code, receipt, _ = run(settings)
        require(code == 0 and receipt["totals"]["loaded"] == 550688, "Full ETL prerequisite failed")
        install(settings)
        install(settings)
        engine = settings.engine()
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql("SET statement_timeout = '45s'")
                report["postgresql_version"] = connection.exec_driver_sql("SHOW server_version").scalar_one()
                controls = [dict(row._mapping) for row in connection.exec_driver_sql((PROJECT / "analytics/checks.sql").read_text())]
                require(all(row["passed"] for row in controls), "Static raw-source reconciliation failed")
                report["controls"] = controls
                print("Checking four directions against raw Olist, full period...", flush=True)
                full = check_case(connection, parameters("2016-09-01", "2018-11-01"))
                print("Checking arbitrary dates + category + state against raw Olist...", flush=True)
                filtered = check_case(connection, parameters("2017-06-15T10:00:00", "2017-09-07T12:00:00", "cama_mesa_banho", "SP"))
                report["full_olist"] = {"sales": full["sales"]["summary"][0], "customers": full["customers"]["summary"][0],
                    "delivery": full["delivery"]["summary"][0], "monthly": full["sales"]["monthly"],
                    "top_categories": full["products"]["by_category"][:10]}
                report["filtered_olist"] = {"parameters": parameters("2017-06-15T10:00:00", "2017-09-07T12:00:00", "cama_mesa_banho", "SP"),
                    "sales": filtered["sales"]["summary"][0], "customers": filtered["customers"]["summary"][0]}
        finally:
            engine.dispose()
        report["checks"].extend(["views_reapply_without_drop", "all_static_controls_pass", "full_olist_raw_reconciliation_all_four_directions",
                                 "arbitrary_dates_category_and_region_raw_reconciliation"])
        environment = os.environ.copy()
        environment.update(PGHOST=str(sock), PGPORT="55433", PGDATABASE="analytics_full", PGUSER="etl_check", PGPASSWORD="")
        env_file = folder / "empty.env"
        env_file.touch()
        cli = subprocess.run([sys.executable, "-m", "analytics.run_query", "sales", "--start", "2017-01-01", "--end", "2018-01-01", "--env-file", str(env_file)],
                             cwd=PROJECT, env=environment, text=True, capture_output=True, timeout=120)
        require(cli.returncode == 0 and json.loads(cli.stdout)["direction"] == "sales", "Actual analytics CLI failed")
        report["checks"].append("actual_cli_returns_valid_json")
        fixture = folder / "fixture"
        write_fixture(fixture, analytics_rows())
        fixture_settings = Settings(str(sock), 55433, "analytics_fixture", "etl_check", "", fixture, PROJECT / "reports/etl")
        code, _, _ = run(fixture_settings)
        require(code == 0, "Analytics fixture ETL failed")
        install(fixture_settings)
        engine = fixture_settings.engine()
        try:
            with engine.connect() as connection:
                connection.exec_driver_sql("SET statement_timeout = '45s'")
                print("Checking hand-calculable edge cases...", flush=True)
                report["synthetic_fixture"] = fixture_checks(connection)
                # Execute invalid intervals in independent transactions so a failure cannot mask later checks.
            for start, end in [("2018-02-01", "2018-02-01"), ("2018-03-01", "2018-02-01")]:
                with engine.connect() as connection:
                    try:
                        connection.execute(text("SELECT * FROM analytics.filtered_orders(CAST(:s AS timestamp),CAST(:e AS timestamp))"), {"s": start, "e": end})
                    except Exception as exc:
                        require(getattr(getattr(exc, "orig", None), "pgcode", None) == "22023", "Wrong error for invalid interval")
                    else:
                        raise AssertionError("Invalid interval accepted")
        finally:
            engine.dispose()
        report["checks"].extend(["mixed_categories_money_additive_order_counts_nonadditive", "multiple_items_payments_reviews_do_not_multiply_money",
            "repeat_within_period_distinguished_from_prior_history", "prior_history_ignores_category_and_region_filters",
            "half_open_timestamp_boundaries", "missing_months_zero_filled_without_lag_jumps", "partial_months_disable_mom",
            "unknown_category_preserved", "latest_review_once_per_order", "missing_invalid_delivery_excluded_from_denominators",
            "empty_selection_zero_counts_null_ratios", "invalid_period_raises_22023"])
    report["checks"].append("temporary_cluster_removed")
    for filename, info in manifest["files"].items():
        require(hashlib.sha256((raw / filename).read_bytes()).hexdigest() == info["sha256"], "Original CSV was modified")
    report["checks"].append("original_csv_unchanged")
    paths = [*sorted((PROJECT / "analytics").glob("*.sql")), *sorted((PROJECT / "analytics").glob("*.py")),
             PROJECT / "database/schema.sql", Path(__file__), PROJECT / "tests/analytics_fixtures.py"]
    report["artifacts_sha256"] = {str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    report["status"] = "passed"
    report["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    return report


if __name__ == "__main__":
    try:
        result = verify()
    except Exception as exc:
        (PROJECT / "docs/analytics_verification.json").write_text(json.dumps({"status": "failed", "error_type": type(exc).__name__}) + "\n")
        raise
    (PROJECT / "docs/analytics_verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=json_value) + "\n")
    print(json.dumps({"status": result["status"], "checks": result["checks"]}, ensure_ascii=False, indent=2))
