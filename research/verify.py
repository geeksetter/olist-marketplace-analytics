"""Independent raw SQL reconciliation and explicit 90-day boundary examples."""

import argparse
import json
import os
import re
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from etl.config import Settings
from research.extract import ROOT, OUTPUT, save_json
from research.statistics import wilson


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-runtime")
    parser.add_argument("--env-file")
    args=parser.parse_args()
    if args.preview_runtime:
        r=json.loads(Path(args.preview_runtime).read_text())
        os.environ.update(PGHOST=r["pg_host"],PGPORT=str(r["pg_port"]),PGDATABASE=r["pg_database"],PGUSER=r["pg_user"],PGPASSWORD="")
        args.env_file=r["env_file"]
    result=json.loads((OUTPUT/"results.json").read_text())
    params={"stable_start":result["config"]["stable_start"],"stable_end":result["config"]["stable_end_exclusive"],
            "cohort_start":result["config"]["cohort_start"],"observation_end":result["config"]["observation_end_exclusive"]}
    pieces=re.split(r"^-- name: ([a-z_]+)\s*\n",(ROOT/"research/checks.sql").read_text(),flags=re.MULTILINE)
    queries=dict(zip(pieces[1::2],pieces[2::2]))
    engine=Settings.from_environment(args.env_file).engine()
    checks={}
    try:
        with engine.connect().execution_options(isolation_level="REPEATABLE READ") as c:
            with c.begin():
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                c.exec_driver_sql("SET LOCAL statement_timeout='90s'")
                for name,sql in queries.items():
                    checks[name]=[dict(row) for row in c.execute(text(sql),params).mappings()]
        for actual,expected in zip(checks["delivery_raw"],result["delivery"]["groups"]):
            assert actual["late"]==bool(expected["late"])
            for column in ("orders","low_scores","before_receipt_reviews"):
                assert actual[column]==expected[column]
            assert abs(float(actual["score_sum"])/actual["orders"]-expected["mean_score"])<1e-12
        raw=checks["retention_raw"][0]
        expected=result["retention"]["funnel"]
        assert raw=={"people":expected["eligible_people"],"repeaters_90":expected["repeaters_90"],"after_day0_repeaters":expected["after_day0_repeaters"]}
        for raw,expected in zip(checks["paired_sales_raw"],result["time"]["periods"]):
            for column in ("orders","items","year"):
                assert raw[column]==expected[column]
            assert raw["item_sales_brl"]==Decimal(expected["item_sales_brl"])
        assert all(row["passed"] for row in checks["boundary_cases"])
        lo,hi=wilson(0,100)
        assert abs(lo)<1e-12 and .036<hi<.038
        lo,hi=wilson(100,100)
        assert .962<lo<.964 and abs(hi-1)<1e-12
        assert wilson(0,0)==(None,None)
        assert result["retention"]["model"]["converged"] and result["retention"]["after_day0_model"]["model"]["converged"]
        save_json(OUTPUT/"validation.json",{"status":"passed","independent_raw_results":checks,
             "analysis_assertions":result["checks"],"wilson_boundaries":"passed","glm_convergence":"passed",
             "source":"research/checks.sql; direct core tables; no analytics views in independent samples"})
        print("PASS independent core reconciliation, maturity boundaries and statistical boundaries",flush=True)
    finally:
        engine.dispose()


if __name__=="__main__":
    main()
