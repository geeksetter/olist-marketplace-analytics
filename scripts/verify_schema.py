"""Validate schema against full source CSVs in a disposable, private PostgreSQL cluster.

This is a schema acceptance check, not the production/idempotent ETL implementation.
No existing PostgreSQL instance or database is contacted.
"""

import argparse
import csv
import hashlib
import json
import shutil
import shlex
import subprocess
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import psycopg2
from psycopg2 import sql


LOAD_ORDER = ["customers", "products", "sellers", "orders", "order_items", "order_payments", "order_reviews"]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def run_check(root, raw_dir):
    tools = {name: shutil.which(name) for name in ["initdb", "pg_ctl"]}
    require(all(tools.values()), "initdb and pg_ctl must be installed and available on PATH")
    profile = json.loads((root / "docs/source_profile.json").read_text())
    manifest = json.loads((root / "docs/source_manifest.json").read_text())
    for table in LOAD_ORDER:
        path = raw_dir / f"olist_{table}_dataset.csv"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(digest == profile["tables"][table]["sha256"], f"Stale source profile for {table}")
        require(digest == manifest["files"][path.name]["sha256"], f"Source manifest mismatch for {table}")

    report = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "isolation": "Disposable cluster, private Unix socket, TCP disabled; cluster removed after check",
              "source": "Original Kaggle Olist version 2; all seven CSVs",
              "artifacts_sha256": {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
                                   for path in sorted((root / "database").glob("*.sql"))},
              "table_rows": {}, "constraints_checked": []}
    with tempfile.TemporaryDirectory(prefix="mp-schema-", dir="/tmp") as temp:
        temp = Path(temp)
        data = temp / "pgdata"
        sock = temp / "socket"
        sock.mkdir(mode=0o700)
        subprocess.run([tools["initdb"], "-D", str(data), "-A", "trust", "--no-locale",
                        "-E", "UTF8", "--username=marketplace_schema_test"],
                       check=True, capture_output=True, text=True)
        options = shlex.join(["-F", "-h", "", "-k", str(sock), "-p", "55432"])
        started = False
        conn = None
        try:
            subprocess.run([tools["pg_ctl"], "-D", str(data), "-o", options,
                            "-l", str(temp / "postgres.log"), "-w", "start"],
                           check=True, capture_output=True, text=True)
            started = True
            conn = psycopg2.connect(host=str(sock), port=55432, dbname="postgres", user="marketplace_schema_test")
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SHOW server_version")
                report["postgresql_version"] = cur.fetchone()[0]
                cur.execute((root / "database/schema.sql").read_text())
                for _ in range(2):
                    cur.execute((root / "database/indexes.sql").read_text())
                report["indexes_can_be_reapplied"] = True
                cur.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='core' AND table_type='BASE TABLE'")
                require(cur.fetchone()[0] == 7, "Expected exactly seven core tables")
                cur.execute("SELECT count(*) FROM core.orders")
                require(cur.fetchone()[0] == 0, "Initial target must be empty")
                report["empty_database_ddl"] = "passed"
                cur.execute((root / "database/check_structure.sql").read_text())

            conn.autocommit = False
            with conn.cursor() as cur:
                for table in LOAD_ORDER:
                    path = raw_dir / f"olist_{table}_dataset.csv"
                    with path.open(newline="", encoding="utf-8") as source:
                        columns = next(csv.reader(source))
                    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='core' AND table_name=%s ORDER BY ordinal_position", (table,))
                    require(columns == [row[0] for row in cur.fetchall()], f"CSV/schema column mismatch: {table}")
                    query = sql.SQL("COPY core.{} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, NULL '', FORCE_NULL ({}))").format(
                        sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.SQL(", ").join(map(sql.Identifier, columns)))
                    with path.open(newline="", encoding="utf-8") as source:
                        cur.copy_expert(query.as_string(cur), source)
                    cur.execute(sql.SQL("SELECT count(*) FROM core.{}").format(sql.Identifier(table)))
                    actual = cur.fetchone()[0]
                    require(actual == profile["tables"][table]["rows"], f"Row count mismatch: {table}")
                    report["table_rows"][table] = actual
                    for col, info in profile["tables"][table]["columns"].items():
                        cur.execute(sql.SQL("SELECT count(*) FROM core.{} WHERE {} IS NULL").format(sql.Identifier(table), sql.Identifier(col)))
                        require(cur.fetchone()[0] == info["null_or_empty"], f"Null mismatch: {table}.{col}")
                report["all_column_null_counts_match_source"] = True
                checks = [("order_items", "price"), ("order_items", "freight_value"), ("order_payments", "payment_value")]
                report["money_checks"] = {}
                for table, column in checks:
                    cur.execute(sql.SQL("SELECT sum({}) FROM core.{}").format(sql.Identifier(column), sql.Identifier(table)))
                    actual = cur.fetchone()[0]
                    expected = Decimal(profile["tables"][table]["columns"][column]["sum"])
                    require(actual == expected, f"Money changed during loading: {table}.{column}")
                    report["money_checks"][f"{table}.{column}"] = str(actual)
            conn.commit()

            probes = [
                ("duplicate_customer_rejected", "23505", "INSERT INTO core.customers SELECT * FROM core.customers LIMIT 1"),
                ("duplicate_review_pair_rejected", "23505", "INSERT INTO core.order_reviews SELECT * FROM core.order_reviews LIMIT 1"),
                ("orphan_payment_rejected", "23503", "INSERT INTO core.order_payments VALUES ('00000000000000000000000000000000', 1, 'voucher', 1, 1.00)"),
                ("negative_price_rejected", "23514", "UPDATE core.order_items SET price=-1 WHERE (order_id, order_item_id)=(SELECT order_id, order_item_id FROM core.order_items LIMIT 1)"),
                ("nan_price_rejected", "23514", "UPDATE core.order_items SET price='NaN'::numeric WHERE (order_id, order_item_id)=(SELECT order_id, order_item_id FROM core.order_items LIMIT 1)"),
                ("invalid_score_rejected", "23514", "UPDATE core.order_reviews SET review_score=6 WHERE (order_id, review_id)=(SELECT order_id, review_id FROM core.order_reviews LIMIT 1)"),
                ("missing_purchase_time_rejected", "23502", "UPDATE core.orders SET order_purchase_timestamp=NULL WHERE order_id=(SELECT order_id FROM core.orders LIMIT 1)"),
            ]
            with conn.cursor() as cur:
                for name, expected_state, query in probes:
                    cur.execute("SAVEPOINT constraint_probe")
                    try:
                        cur.execute(query)
                    except psycopg2.Error as exc:
                        require(exc.pgcode == expected_state, f"Unexpected SQLSTATE for {name}: {exc.pgcode}")
                        cur.execute("ROLLBACK TO SAVEPOINT constraint_probe")
                        cur.execute("RELEASE SAVEPOINT constraint_probe")
                        report["constraints_checked"].append(name)
                    else:
                        raise AssertionError(f"Constraint not enforced: {name}")
                cur.execute((root / "database/check_data.sql").read_text())
                report["check_sql_files_execute"] = True
                cur.execute("SELECT count(*) FROM (SELECT review_id FROM core.order_reviews GROUP BY review_id HAVING count(*)>1) d")
                report["non_unique_review_ids_preserved"] = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM core.order_payments WHERE payment_installments=0")
                report["zero_installment_rows_preserved"] = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM core.orders WHERE order_status='delivered' AND order_delivered_customer_date IS NULL")
                report["delivered_without_delivery_time_preserved"] = cur.fetchone()[0]
                cur.execute("SELECT count(DISTINCT customer_unique_id) FROM core.customers")
                report["distinct_people"] = cur.fetchone()[0]
            conn.rollback()
            report["total_rows"] = sum(report["table_rows"].values())
            report["status"] = "passed"
            report["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
        finally:
            if conn:
                conn.close()
            if started:
                subprocess.run([tools["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"],
                               check=True, capture_output=True, text=True)
    report["temporary_cluster_removed"] = True
    return report


if __name__ == "__main__":
    project = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=project / "data/raw")
    parser.add_argument("--report", type=Path, default=project / "docs/schema_verification.json")
    args = parser.parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = run_check(project, args.raw_dir)
    except Exception as exc:
        args.report.write_text(json.dumps({"status": "failed", "error": f"{type(exc).__name__}: {exc}",
                                         "completed_at_utc": datetime.now(timezone.utc).isoformat()},
                                        ensure_ascii=False, indent=2) + "\n")
        raise
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
