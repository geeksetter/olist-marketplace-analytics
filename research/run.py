"""Run read-only extraction and research; see research/README.md."""

import argparse
import hashlib
import importlib.metadata
import json
from datetime import datetime, timezone

import pandas as pd

from research import delivery, retention, time_series
from research.extract import ROOT, OUTPUT, load, save_json
from research.statistics import decimal_sum


def analyze(data, metadata, config):
    orders, cohorts = data["orders"], data["cohorts"]
    controls=metadata["raw_controls"]
    sales=orders.loc[orders.is_completed_sale]
    assert orders.order_id.is_unique and cohorts.customer_unique_id.is_unique
    assert len(orders)==metadata["coverage"]["source_orders"]
    assert len(sales)==controls["orders"]
    assert sales.customer_unique_id.nunique()==controls["people"]
    assert int(sales.item_count.sum())==controls["items"]
    assert str(decimal_sum(sales.item_sales_brl))==str(controls["item_sales_brl"])
    quality={"source_orders":len(orders),"unique_order_ids":orders.order_id.nunique(),"completed_orders":len(sales),
       "completed_people":sales.customer_unique_id.nunique(),"missing_delivery_date":int(sales.order_delivered_customer_date.isna().sum()),
       "invalid_delivery_date":int((sales.order_delivered_customer_date.notna() & ~sales.delivery_duration_valid).sum()),
       "missing_latest_review":int(sales.latest_review_score.isna().sum()),
       "orders_with_multiple_reviews":int(orders.review_count.gt(1).sum()),
       "completed_latest_review_before_receipt":int(sales.latest_review_answer_timestamp.lt(sales.order_delivered_customer_date).sum()),
       "completed_unknown_category":int(sales.primary_category.eq("__unknown__").sum()),
       "completed_multi_category_orders":int(sales.category_count.gt(1).sum()),
       "original_controls":controls}
    result={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"source_extracted_at_utc":metadata["extracted_at_utc"],
            "config":config,"quality":quality,"delivery":delivery.analyze(orders,config),
            "retention":retention.analyze(cohorts,config),
            "time":time_series.analyze(orders,data["monthly"],data["daily"],config)}
    assert sum(row["orders"] for row in result["delivery"]["groups"])==result["delivery"]["funnel"]["analyzed_orders"]
    r=result["retention"]
    assert sum(row["customers"] for row in r["category_rates"])==r["funnel"]["eligible_people"]
    assert sum(row["repeaters_90"] for row in r["category_rates"])==r["funnel"]["repeaters_90"]
    assert r["funnel"]["eligible_people"]+r["funnel"]["first_purchase_before_start"]+r["funnel"]["insufficient_90_day_followup_after_start"]==r["funnel"]["observed_people"]
    assert r["same_population_90_vs_120"]["repeaters_120"] >= r["same_population_90_vs_120"]["repeaters_90"]
    assert r["funnel"]["after_day0_repeaters"] <= r["funnel"]["repeaters_90"]
    result["checks"]=["one_row_per_order_and_person", "raw_core_order_people_item_money_reconciliation",
         "delivery_group_denominators_reconcile", "retention_cohort_funnel_reconciles", "category_people_and_repeaters_add_up",
         "90_day_repeat_count_not_above_120_on_same_people", "excluding_day0_cannot_increase_repeats",
         "paired_months_every_calendar_day_observed", "sales_order_aov_bridge_reconciles", "category_state_mix_bridge_reconciles"]
    result["versions"]={name:importlib.metadata.version(name) for name in
       ("pandas","numpy","SQLAlchemy","scipy","statsmodels","matplotlib","nbformat","nbclient")}
    result["analysis_sha256"]={str(path.relative_to(ROOT)):hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted((ROOT/"research").glob("*.py"))}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file")
    parser.add_argument("--preview-runtime")
    parser.add_argument("--from-cache",action="store_true",help="Offline replay of the saved private extraction")
    parser.add_argument("--no-render",action="store_true")
    args=parser.parse_args()
    config=json.loads((ROOT/"research/config.json").read_text())
    data,metadata=load(config,args.preview_runtime,args.env_file,args.from_cache)
    result=analyze(data,metadata,config)
    save_json(OUTPUT/"results.json",result)
    for direction,tables in (("delivery",("groups","models","review_coverage","duration_bands")),
                             ("retention",("category_rates","standardized","monthly_cohorts")),
                             ("time",("periods","paired_months","mix_cells","category_growth","monthly","tail_daily"))):
        for table in tables:
            pd.DataFrame(result[direction][table]).to_csv(OUTPUT/f"{direction}_{table}.csv",index=False)
    if not args.no_render:
        from research.report import render
        render(result)
    print("Research complete: reports/research/results.json",flush=True)


if __name__=="__main__":
    main()
