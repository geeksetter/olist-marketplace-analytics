"""Bound parameters, one read-only snapshot, offline cache kept out of deliverables."""

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from analytics.queries import json_value
from etl.config import Settings

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "reports/research"


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=json_value) + "\n")


def queries():
    parts = re.split(r"^-- name: ([a-z_]+)\s*\n", (ROOT / "research/extract.sql").read_text(), flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def load(config, runtime=None, env_file=None, from_cache=False):
    folder = OUTPUT / "_cache"
    folder.mkdir(parents=True, exist_ok=True)
    frames = ("orders", "cohorts", "monthly", "daily")
    if from_cache:
        metadata = json.loads((OUTPUT / "source.json").read_text())
        if metadata["config"] != config:
            raise ValueError("Cached extraction uses different parameters; run a fresh SQL extraction")
        for name in frames:
            if hashlib.sha256((folder/f"{name}.parquet").read_bytes()).hexdigest() != metadata["cache_sha256"][name]:
                raise ValueError(f"Private cached data changed: {name}; run a fresh SQL extraction")
        if any(hashlib.sha256(sql.encode()).hexdigest()!=metadata["queries"][name]["sha256"] for name,sql in queries().items()):
            raise ValueError("Extraction SQL changed; run a fresh SQL extraction")
        return {name: pd.read_parquet(folder / f"{name}.parquet") for name in frames}, metadata
    if runtime:
        value = json.loads(Path(runtime).read_text())
        if value.get("status") != "running":
            raise ValueError("Preview is not running")
        os.environ.update(PGHOST=value["pg_host"], PGPORT=str(value["pg_port"]), PGDATABASE=value["pg_database"],
                          PGUSER=value["pg_user"], PGPASSWORD="")
        env_file = value["env_file"]
    engine = Settings.from_environment(env_file).engine()
    sql = queries()
    data = {}
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
            with conn.begin():
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                conn.exec_driver_sql("SET LOCAL statement_timeout = '120s'")
                coverage = dict(conn.execute(text(sql["coverage"])).mappings().one())
                params = {
                    "source_start": coverage["min_purchase_date"].replace(day=1),
                    "source_end": (pd.Timestamp(coverage["max_purchase_date"]) + pd.Timedelta(days=1)).to_pydatetime(),
                    "stable_start": config["stable_start"], "cohort_start": config["cohort_start"],
                    "observation_end": config["observation_end_exclusive"], "window_days": config["repeat_window_days"],
                    "sensitivity_days": config["sensitivity_window_days"],
                }
                schema = [dict(row) for row in conn.execute(text(sql["schema"])).mappings()]
                controls = dict(conn.execute(text(sql["raw_controls"])).mappings().one())
                for name in frames:
                    data[name] = pd.read_sql_query(text(sql[name]), conn, params=params, coerce_float=False)
                    # Money remains Decimal. Delivery duration is a display/model quantity.
                    if name == "orders":
                        data[name]["delivery_days"] = pd.to_numeric(data[name]["delivery_days"])
                    data[name].to_parquet(folder / f"{name}.parquet", index=False)
                    print(f"SQL {name}: {len(data[name]):,} rows", flush=True)
                metadata = {"provider": "PostgreSQL", "version": conn.exec_driver_sql("SHOW server_version").scalar(),
                    "extracted_at_utc": datetime.now(timezone.utc).isoformat(), "config": config,
                    "coverage": coverage, "parameters": params, "raw_controls": controls,
                    "queries": {name: {"sql": query, "sha256": hashlib.sha256(query.encode()).hexdigest()}
                                for name, query in sql.items()},
                    "source_files": ["analytics/views.sql", "docs/metrics.md", "docs/source_manifest.json", "research/extract.sql"],
                    "source_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                        for name in ("analytics/views.sql", "docs/metrics.md", "docs/source_manifest.json", "research/extract.sql")},
                    "cache_rows": {name: len(data[name]) for name in frames},
                    "cache_sha256": {name: hashlib.sha256((folder / f"{name}.parquet").read_bytes()).hexdigest() for name in frames}}
                save_json(OUTPUT / "schema_observed.json", schema)
                save_json(OUTPUT / "source.json", metadata)
    finally:
        engine.dispose()
    return data, metadata
