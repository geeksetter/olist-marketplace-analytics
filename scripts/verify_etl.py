"""Exercise the real CLI twice on full Olist, then failures/rollback on tiny fixtures.

Uses only a newly created PostgreSQL cluster, removed on exit. Never contacts a
user's running PostgreSQL server or reads their .env file.
"""

import argparse
import copy
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

import pandas as pd
import psycopg2
import sqlalchemy
from psycopg2 import sql

from etl.config import Settings
from etl.contracts import TABLES
from etl.database import summary
from etl.load_data import run
from tests.fixtures import rows, write_fixture


def require(condition, message):
    if not condition:
        raise AssertionError(message)


@contextmanager
def sandbox():
    commands = {name: shutil.which(name) for name in ("initdb", "pg_ctl")}
    require(all(commands.values()), "Install PostgreSQL and put initdb/pg_ctl on PATH")
    with tempfile.TemporaryDirectory(prefix="mp-etl-", dir="/tmp") as tmp:
        folder = Path(tmp)
        data, sock = folder / "pg", folder / "sock"
        sock.mkdir(mode=0o700)
        subprocess.run([commands["initdb"], "-D", str(data), "-A", "trust", "--no-locale", "-E", "UTF8", "--username=etl_check"],
                       check=True, capture_output=True, text=True)
        options = shlex.join(["-F", "-h", "", "-k", str(sock), "-p", "55433"])
        subprocess.run([commands["pg_ctl"], "-D", str(data), "-o", options, "-l", str(folder / "pg.log"), "-w", "start"],
                       check=True, capture_output=True, text=True)
        try:
            yield folder, sock
        finally:
            subprocess.run([commands["pg_ctl"], "-D", str(data), "-m", "fast", "-w", "stop"],
                           check=True, capture_output=True, text=True)


def create_database(sock, database):
    conn = psycopg2.connect(host=str(sock), port=55433, user="etl_check", dbname="postgres")
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    finally:
        conn.close()
    with psycopg2.connect(host=str(sock), port=55433, user="etl_check", dbname=database) as conn:
        with conn.cursor() as cur:
            cur.execute((PROJECT / "database/schema.sql").read_text())
            cur.execute((PROJECT / "database/indexes.sql").read_text())


def capture(settings):
    engine = settings.engine()
    try:
        with engine.connect() as conn:
            return {spec.name: {**summary(conn, spec), "fingerprint": conn.exec_driver_sql(
                f"SELECT md5(coalesce(string_agg(md5(t::text), '' ORDER BY {', '.join(spec.key)}), '')) FROM core.{spec.name} t").scalar_one()}
                for spec in TABLES}
    finally:
        engine.dispose()


def statement(settings, command):
    engine = settings.engine()
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(command)
    finally:
        engine.dispose()


def full_cli(sock, raw, reports, env_file):
    environment = os.environ.copy()
    environment.update(PGHOST=str(sock), PGPORT="55433", PGDATABASE="full_olist", PGUSER="etl_check",
                       PGPASSWORD="etl-secret-must-not-be-logged", ETL_RAW_DIR=str(raw), ETL_REPORT_DIR=str(reports))
    completed = subprocess.run([sys.executable, "-m", "etl.load_data", "--env-file", str(env_file)],
                               cwd=PROJECT, env=environment, capture_output=True, text=True, timeout=240)
    require(completed.returncode == 0, f"Full CLI load failed: {completed.stdout} {completed.stderr}")
    receipt = json.loads(completed.stdout.strip().splitlines()[-1])
    result = json.loads(Path(receipt["report"]).read_text())
    require(result["transaction"] == "committed", "Full run did not confirm commit")
    return result, receipt["report"]


def verify(raw, reports):
    manifest = json.loads((PROJECT / "docs/source_manifest.json").read_text())
    profile = json.loads((PROJECT / "docs/source_profile.json").read_text())
    for spec in TABLES:
        require(hashlib.sha256((raw / spec.filename).read_bytes()).hexdigest() == manifest["files"][spec.filename]["sha256"],
                f"Verification expects the original Olist v2 file: {spec.filename}")
    result = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "scope": "Two real CLI runs on all seven original Olist v2 CSVs; failure probes use explicitly synthetic tiny fixtures",
              "versions": {"python": sys.version.split()[0], "pandas": pd.__version__, "sqlalchemy": sqlalchemy.__version__,
                           "psycopg2": psycopg2.__version__.split()[0]}, "checks": []}
    with sandbox() as (folder, sock):
        create_database(sock, "full_olist")
        create_database(sock, "fixture_olist")
        env_file = folder / "unused.env"
        # Demonstrates that exported environment wins over .env, even for credentials.
        env_file.write_text("PGHOST=unreachable.invalid\nPGPORT=1\nPGUSER=wrong_user\nPGPASSWORD=wrong_password\n")
        print("Loading full Olist dataset, first run...", flush=True)
        first, first_path = full_cli(sock, raw, reports, env_file)
        require(first["totals"]["loaded"] == 550688 and first["totals"]["rejected"] == 0, "Unexpected initial counts")
        print("Repeating full Olist load against the same database...", flush=True)
        second, second_path = full_cli(sock, raw, reports, env_file)
        require(second["totals"]["loaded"] == 0 and second["totals"]["unchanged"] == 550688, "Second run is not idempotent")
        require(second["totals"]["rejected"] == 0, "Unexpected rejections on second run")
        for spec in TABLES:
            before = first["tables"][spec.name]["database_after"]
            after = second["tables"][spec.name]["database_after"]
            require(before == after and after["rows"] == profile["tables"][spec.name]["rows"], f"Counts changed: {spec.name}")
            for col in spec.money_columns:
                require(after["money"][col] == profile["tables"][spec.name]["columns"][col]["sum"], f"Money mismatch: {spec.name}.{col}")
        result["checks"].extend(["full_source_load", "repeat_without_duplicates_or_money_changes", "full_row_reconciliation", "exported_environment_overrides_dotenv"])
        result["full_runs"] = [{"report": str(Path(path).relative_to(PROJECT)), "totals": run_report["totals"],
                                "transaction": run_report["transaction"], "tables": run_report["tables"],
                                "issues_summary": run_report["issues_summary"]}
                               for run_report, path in [(first, first_path), (second, second_path)]]

        fixture = folder / "fixture"
        write_fixture(fixture)
        settings = Settings(str(sock), 55433, "fixture_olist", "etl_check", "etl-secret-must-not-be-logged", fixture, reports)
        code, receipt, directory = run(settings)
        require(code == 0 and receipt["totals"]["loaded"] == 12, "Fixture setup failed")
        baseline = capture(settings)
        cases = [
            ("invalid_date", "orders", "order_purchase_timestamp", "2018-02-30 12:00:00"),
            ("orphan_reference", "order_items", "product_id", "0" * 32),
            ("excess_money_precision", "order_items", "price", "12.345"),
        ]
        failure_receipts = []
        for name, table, col, value in cases:
            data = rows()
            data[table][0][col] = value
            write_fixture(fixture, data)
            code, receipt, directory = run(settings)
            require(code == 2 and receipt["transaction"] == "not_started", f"Invalid source accepted: {name}")
            require(receipt["totals"]["loaded"] == 0 and capture(settings) == baseline, f"Bad source changed DB: {name}")
            result["checks"].append(name + "_does_not_change_database")
            failure_receipts.append({"case": name, "status": receipt["status"], "transaction": receipt["transaction"],
                                     "report": str((directory / "report.json").relative_to(PROJECT))})
        data = rows()
        data["order_items"].append(data["order_items"][0].copy())
        write_fixture(fixture, data)
        code, receipt, directory = run(settings)
        require(code == 2 and capture(settings) == baseline, "Duplicate source was silently accepted")
        result["checks"].append("duplicate_source_is_rejected_without_deleting_rows")
        write_fixture(fixture)
        broken = fixture / "olist_orders_dataset.csv"
        broken.write_text(broken.read_text() + '"unclosed quote\n')
        code, receipt, directory = run(settings)
        require(code == 2 and capture(settings) == baseline, "Malformed CSV changed database")
        result["checks"].append("malformed_csv_is_rejected_without_changes")

        extended = copy.deepcopy(rows())
        extended["customers"].append({**extended["customers"][0], "customer_id": "6" * 32})
        extended["orders"].append({**extended["orders"][0], "order_id": "7" * 32, "customer_id": "6" * 32})
        extended["order_items"].append({**extended["order_items"][0], "order_id": "7" * 32})
        extended["order_payments"].append({**extended["order_payments"][0], "order_id": "7" * 32})
        write_fixture(fixture, extended)
        statement(settings, """CREATE FUNCTION core.fail_etl_test() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Deliberate ETL rollback probe' USING ERRCODE='23514'; END $$;
            CREATE TRIGGER fail_etl_test BEFORE INSERT ON core.order_payments FOR EACH ROW EXECUTE FUNCTION core.fail_etl_test();""")
        code, receipt, directory = run(settings)
        require(code == 3 and receipt["transaction"] == "rolled_back", "Database failure was not rolled back")
        require(sum(t["insert_attempted"] for t in receipt["tables"].values()) > 0, "Rollback probe did not reach any inserts")
        require(receipt["totals"]["loaded"] == 0 and capture(settings) == baseline, "Partial writes survived rollback")
        result["checks"].append("mid_transaction_failure_rolls_back_earlier_table_inserts")
        failure_receipts.append({"case": "mid_transaction_failure", "status": receipt["status"],
                                 "transaction": receipt["transaction"], "report": str((directory / "report.json").relative_to(PROJECT))})
        statement(settings, "DROP TRIGGER fail_etl_test ON core.order_payments; DROP FUNCTION core.fail_etl_test()")
        code, receipt, directory = run(settings)
        require(code == 0 and receipt["totals"]["loaded"] == 4, "Snapshot extension did not insert the four new rows")
        result["checks"].append("new_keys_can_extend_a_complete_snapshot")
        baseline = capture(settings)
        conflict = copy.deepcopy(extended)
        conflict["order_items"][0]["price"] = "99.99"
        write_fixture(fixture, conflict)
        code, receipt, directory = run(settings)
        require(code == 4 and capture(settings) == baseline, "Changed existing value was silently overwritten")
        result["checks"].append("changed_existing_key_rejected_without_overwrite")
        missing = copy.deepcopy(extended)
        missing["order_items"].pop()
        write_fixture(fixture, missing)
        code, receipt, directory = run(settings)
        require(code == 4 and capture(settings) == baseline, "Incomplete snapshot silently deleted target rows")
        result["checks"].append("target_rows_missing_from_source_are_not_deleted")
        write_fixture(fixture, extended)
        statement(settings, "ALTER TABLE core.orders ADD COLUMN unexpected_column text")
        code, receipt, directory = run(settings)
        require(code == 3 and receipt["error"]["type"] == "SchemaMismatch", "Schema mismatch was not detected")
        result["checks"].append("incompatible_target_schema_rejected")
        result["failure_examples"] = failure_receipts
        for report_path in reports.rglob("*.json*"):
            require("etl-secret-must-not-be-logged" not in report_path.read_text(), "Credential leaked into a report")
        result["checks"].append("password_absent_from_reports_and_logs")
        result["versions"]["postgresql"] = subprocess.check_output(["postgres", "--version"], text=True).strip()

    for spec in TABLES:
        require(hashlib.sha256((raw / spec.filename).read_bytes()).hexdigest() == manifest["files"][spec.filename]["sha256"],
                f"Original CSV was modified: {spec.filename}")
    result["checks"].extend(["original_csv_hashes_unchanged", "temporary_cluster_stopped_and_removed"])
    # Keep a small, portable evidence set in docs; bulk runtime logs stay gitignored.
    examples = [(name, entry) for name, entry in zip(("first_load", "repeat_load"), result["full_runs"])]
    examples += [(entry["case"], entry) for entry in result["failure_examples"]]
    for name, entry in examples:
        original = PROJECT / entry["report"]
        destination = PROJECT / "docs/etl_examples" / name
        destination.mkdir(parents=True, exist_ok=True)
        for filename in ("report.json", "events.jsonl", "issues.jsonl"):
            shutil.copy2(original.parent / filename, destination / filename)
        entry["report"] = str((destination / "report.json").relative_to(PROJECT))
    paths = [*sorted((PROJECT / "etl").glob("*.py")), PROJECT / "database/schema.sql", Path(__file__)]
    result["artifacts_sha256"] = {str(path.relative_to(PROJECT)): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    result["status"] = "passed"
    result["completed_at_utc"] = datetime.now(timezone.utc).isoformat()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=PROJECT / "data/raw")
    parser.add_argument("--report", type=Path, default=PROJECT / "docs/etl_verification.json")
    args = parser.parse_args()
    try:
        report = verify(args.raw_dir.resolve(), PROJECT / "reports/etl")
    except Exception as exc:
        args.report.write_text(json.dumps({"status": "failed", "error_type": type(exc).__name__}) + "\n")
        raise
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"status": report["status"], "checks": report["checks"], "report": str(args.report)}, ensure_ascii=False, indent=2))
