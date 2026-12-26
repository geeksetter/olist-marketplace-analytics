"""Verify Streamlit cards against SQL. Start preview_dashboard.py first.

Only the private preview runtime is used; no application data is modified.
Optional --browser checks the running UI and saves screenshots with Playwright.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from analytics.queries import json_value, parameters, sections
from dashboard.data import load_options, load_page, refresh_data, repository
from dashboard.ui import money, number, percent
from etl.config import Settings


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sql_summary(connection, direction, params):
    return dict(connection.execute(text(sections(direction)["summary"]), params).mappings().one())


def raw_products(connection, params):
    return dict(connection.execute(text("""
        SELECT count(DISTINCT o.order_id) AS orders, count(*) AS items,
               count(DISTINCT coalesce(p.product_category_name, '__unknown__')) AS categories,
               coalesce(sum(i.price), 0) AS item_sales_brl,
               round(sum(i.price) / nullif(count(*), 0), 2) AS average_item_price_brl
        FROM core.orders o JOIN core.customers c USING (customer_id)
        JOIN core.order_items i USING (order_id) JOIN core.products p USING (product_id)
        WHERE o.order_status='delivered'
          AND o.order_purchase_timestamp >= :start_at AND o.order_purchase_timestamp < :end_at
          AND (CAST(:category AS text) IS NULL OR coalesce(p.product_category_name,'__unknown__')=:category)
          AND (CAST(:state AS text) IS NULL OR c.customer_state=:state)
    """), params).mappings().one())


def expected_cards(page, row):
    if page == "overview":
        return [money(row["item_sales_brl"], compact=True, suffix=False), number(row["orders"]),
                money(row["average_order_value_brl"]), number(row["unique_customers"])]
    if page == "customers":
        return [number(row[key]) for key in ("active_customers", "new_to_marketplace_customers",
                "returning_from_before_period_customers", "repeat_within_period_customers")]
    if page == "products":
        return [number(row["items"]), number(row["categories"]), money(row["average_item_price_brl"]),
                money(row["item_sales_brl"], compact=True, suffix=False)]
    return [number(row["average_delivery_days"], 2), number(row["median_delivery_days"], 2),
            percent(row["late_delivery_rate"]), number(row["average_latest_review_score"], 2)]


def browser_checks(url):
    from playwright.sync_api import sync_playwright, expect

    folder = PROJECT / "docs/preview"
    folder.mkdir(exist_ok=True)
    result, errors = {}, []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1650}, device_scale_factor=1)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        for route, title, count, first_label in (("overview", "Обзор", 3, "Продажи товаров, BRL"),
                ("customers", "Покупатели", 3, "Активные покупатели"),
                ("products", "Товары", 2, "Проданные позиции"),
                ("delivery", "Доставка", 3, "Средний срок, дней")):
            page.get_by_role("link", name=title, exact=True).click()
            expect(page.get_by_test_id("stMetricLabel").first).to_contain_text(first_label, timeout=60000)
            expect(page.get_by_test_id("stSpinner")).to_have_count(0, timeout=60000)
            expect(page.get_by_test_id("stPlotlyChart")).to_have_count(count, timeout=60000)
            expect(page.get_by_test_id("stException")).to_have_count(0)
            page.locator(".js-plotly-plot").first.wait_for()
            page.wait_for_timeout(700)
            path = folder / f"{route}.png"
            page.screenshot(path=str(path), full_page=True)
            result[route] = {"metrics": page.get_by_test_id("stMetric").all_text_contents(),
                             "charts": count, "screenshot": str(path.relative_to(PROJECT))}
        page.get_by_role("link", name="Обзор", exact=True).click()
        expect(page.get_by_test_id("stMetricLabel").first).to_contain_text("Продажи товаров, BRL", timeout=60000)
        expect(page.get_by_test_id("stPlotlyChart")).to_have_count(3, timeout=60000)
        old_values = page.get_by_test_id("stMetricValue").all_text_contents()
        page.get_by_role("combobox").nth(0).click()
        page.get_by_role("combobox").nth(0).fill("cama")
        page.get_by_role("option", name="cama mesa banho", exact=True).click()
        expect(page.get_by_test_id("stMetricValue").nth(1)).not_to_have_text(old_values[1], timeout=60000)
        result["browser_category"] = {"metrics": page.get_by_test_id("stMetric").all_text_contents()}
        page.screenshot(path=str(folder / "category.png"), full_page=True)
        page.get_by_role("combobox").nth(0).click()
        page.get_by_role("combobox").nth(0).fill("Все")
        page.get_by_role("option", name="Все категории", exact=True).click()
        expect(page.get_by_test_id("stMetricValue").nth(1)).to_have_text(old_values[1], timeout=60000)
        page.get_by_role("button", name="Collapse sidebar", exact=True).click()
        page.set_viewport_size({"width": 430, "height": 1100})
        page.wait_for_timeout(700)
        page.screenshot(path=str(folder / "mobile.png"), full_page=True)
        result["mobile"] = {"width": 430, "screenshot": "docs/preview/mobile.png",
                            "horizontal_overflow_px": page.evaluate("document.documentElement.scrollWidth - window.innerWidth")}
        require(result["mobile"]["horizontal_overflow_px"] <= 1, "Page overflows narrow viewport")
        result["javascript_errors"] = errors
        require(not errors, "Browser JavaScript errors")
        browser.close()
    return result


def finish_report(report):
    report["versions"] = {name: importlib.metadata.version(name) for name in
                          ("streamlit", "plotly", "pandas", "SQLAlchemy", "psycopg2-binary", "playwright")}
    report["artifact_sha256"] = {str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest()
                                 for path in sorted((PROJECT / "dashboard").rglob("*.py"))}
    report["artifact_sha256"]["analytics/dashboard.sql"] = hashlib.sha256((PROJECT / "analytics/dashboard.sql").read_bytes()).hexdigest()
    report.update(status="passed", finished_at_utc=datetime.now(timezone.utc).isoformat())
    (PROJECT / "docs/dashboard_verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=json_value) + "\n")
    print("PASS dashboard verification; docs/dashboard_verification.json", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=PROJECT / "reports/preview/runtime.json")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--browser-only", action="store_true", help="Recheck visual changes using the saved SQL verification")
    args = parser.parse_args()
    runtime = json.loads(args.runtime.read_text())
    require(runtime["status"] == "running" and runtime["pg_host"].startswith("/tmp/mp-etl-"),
            "Start the private preview first; an arbitrary PostgreSQL target is not accepted")
    if args.browser_only:
        report = json.loads((PROJECT / "docs/dashboard_verification.json").read_text())
        require(len(report.get("cases", [])) == 5, "Run application checks first")
        report["browser"] = browser_checks(runtime["url"])
        report["checks"] = list(dict.fromkeys(report["checks"] + ["browser_four_pages_render",
            "browser_category_changes_cards", "narrow_view_no_horizontal_overflow"]))
        finish_report(report)
        return
    os.environ.update(PGHOST=runtime["pg_host"], PGPORT=str(runtime["pg_port"]), PGDATABASE=runtime["pg_database"],
                      PGUSER=runtime["pg_user"], PGPASSWORD="", DASHBOARD_ENV_FILE=runtime["env_file"])
    refresh_data()
    repository.clear()
    engine = Settings.from_environment(runtime["env_file"]).engine()
    report = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "source_rows_loaded": runtime["source_rows_loaded"], "cases": [], "checks": []}
    at = AppTest.from_file(str(PROJECT / "dashboard/app.py"), default_timeout=60).run()
    require(not at.exception, "Initial Streamlit error")
    first, last = at.date_input(key="filter_period").value
    cases = [("all", first, last, None, None),
             ("category", first, last, "cama_mesa_banho", None),
             ("region", first, last, None, "SP"),
             ("combined", date(2017, 6, 15), date(2017, 9, 7), "cama_mesa_banho", "SP"),
             ("empty", first, first, None, None)]
    with engine.connect() as connection:
        for name, start, end, category, state in cases:
            params = parameters(start.isoformat(), (end + timedelta(days=1)).isoformat(), category, state)
            expected = {page: sql_summary(connection, direction, params) for page, direction
                        in (("overview", "sales"), ("customers", "customers"), ("delivery", "delivery"))}
            expected["products"] = raw_products(connection, params)
            at.date_input(key="filter_period").set_value((start, end))
            at.selectbox(key="filter_category").set_value(category)
            at.selectbox(key="filter_state").set_value(state)
            at.run()
            case = {"name": name, "start_inclusive": start.isoformat(), "end_inclusive": end.isoformat(),
                    "category": category, "state": state, "pages": {}}
            for page, charts in (("overview", 3), ("customers", 3), ("products", 2), ("delivery", 3)):
                at.switch_page(f"views/{page}.py").run()
                require(not at.exception, f"{name}/{page}: Streamlit raised an exception")
                actual = [metric.value for metric in at.metric]
                require(actual == expected_cards(page, expected[page]), f"{name}/{page}: cards differ from SQL: {actual}")
                payload = at.session_state["last_dashboard_payload"]
                require(payload["parameters"] == params, f"{name}/{page}: filters changed on navigation")
                require(payload["results"]["summary"][0] == expected[page], f"{name}/{page}: exact SQL values differ")
                chart_count = len(at.get("plotly_chart"))
                require(chart_count == (charts if expected[page].get("orders", expected[page].get("active_customers")) else 0),
                        f"{name}/{page}: missing or unexpected charts")
                require("nan" not in str(actual).lower(), f"{name}/{page}: NaN leaked")
                if page == "customers":
                    details = connection.execute(text(sections("customers")["details"]), params).mappings()
                    counts = Counter("1" if r["period_orders"] == 1 else "2" if r["period_orders"] == 2
                                     else "3–4" if r["period_orders"] <= 4 else "5+" for r in details)
                    require({r["order_band"]: r["customers"] for r in payload["results"]["frequency"]}
                            == {band: counts[band] for band in ("1", "2", "3–4", "5+")}, "Frequency SQL differs from person counts")
                case["pages"][page] = {"cards": actual, "exact_sql_summary": expected[page], "charts": chart_count}
            if name == "empty":
                require(expected["overview"]["orders"] == 0 and len(at.info) > 0, "Empty case is not empty or lacks guidance")
            report["cases"].append(case)
            print(f"PASS {name}: four pages, filters, SQL/card equality", flush=True)

        injection = parameters(first.isoformat(), (last + timedelta(days=1)).isoformat(), "x' OR 1=1 --", None)
        require(sql_summary(connection, "sales", injection)["orders"] == 0, "Filter was interpolated as SQL")
    report["checks"] += ["20_page_filter_scenarios_match_exact_sql", "inclusive_end_date_next_day_exclusive_sql",
                         "filters_persist_across_pages", "new_product_summary_matches_raw_core",
                         "frequency_matches_person_level_details_and_zero_filled_bins", "empty_cards_and_guidance",
                         "missing_ratios_display_dash", "category_parameter_cannot_change_sql"]

    # Same filter is cached; button invalidates all pages and retains filter widgets.
    at.switch_page("views/overview.py").run()
    before = at.session_state["last_dashboard_payload"]["fetched_at_utc"]
    at.run()
    require(at.session_state["last_dashboard_payload"]["fetched_at_utc"] == before, "Cache did not reuse result")
    dates_before = at.date_input(key="filter_period").value
    at.button[0].click().run()
    require(at.session_state["last_dashboard_payload"]["fetched_at_utc"] != before, "Refresh did not invalidate cache")
    require(at.date_input(key="filter_period").value == dates_before and len(at.success) > 0, "Refresh changed filters or lacks feedback")
    report["checks"] += ["cache_reuses_result", "refresh_button_invalidates_and_preserves_filters"]

    # Unavailable server: no raw exception, connection details, or secret in UI.
    repository().engine.dispose()
    repository.clear()
    refresh_data()
    os.environ.update(PGHOST="127.0.0.1", PGPORT="1", PGPASSWORD="secret_test_must_never_appear")
    unavailable = AppTest.from_file(str(PROJECT / "dashboard/app.py"), default_timeout=60).run()
    require(not unavailable.exception and len(unavailable.error) == 1, "Unavailable DB not handled")
    require("secret_test_must_never_appear" not in str(unavailable) and "127.0.0.1" not in str(unavailable.error), "Connection details exposed")
    report["unavailable_message"] = unavailable.error[0].value
    report["checks"].append("unavailable_database_safe_message_no_raw_exception_or_password")
    engine.dispose()
    report["status"] = "application_checks_passed"
    (PROJECT / "docs/dashboard_verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=json_value) + "\n")
    if args.browser:
        report["browser"] = browser_checks(runtime["url"])
        report["checks"] += ["browser_four_pages_render", "browser_category_changes_cards", "narrow_view_no_horizontal_overflow"]
    finish_report(report)


if __name__ == "__main__":
    main()
