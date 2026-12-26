import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from research.statistics import coefficient, wilson


def analyze(orders, config):
    stable = orders.loc[orders.is_completed_sale &
        orders.order_purchase_timestamp.ge(pd.Timestamp(config["stable_start"])) &
        orders.order_purchase_timestamp.lt(pd.Timestamp(config["stable_end_exclusive"]))].copy()
    required_dates = stable.delivery_duration_valid & stable.order_estimated_delivery_date.notna()
    chosen = stable.loc[required_dates & stable.latest_review_score.notna()].copy()
    chosen["late"] = chosen.delivery_late.astype(int)
    chosen["score"] = chosen.latest_review_score.astype(float)
    chosen["low_score"] = chosen.score.le(2).astype(int)
    chosen["month"] = chosen.order_purchase_timestamp.dt.strftime("%Y-%m")
    for column in ("month", "primary_category", "customer_state"):
        chosen[column] = chosen[column].astype(object)
    chosen["log_sales"] = np.log1p(chosen.item_sales_brl.astype(float))
    chosen["log_items"] = np.log1p(chosen.item_count)
    chosen["after_receipt"] = chosen.latest_review_answer_timestamp.ge(chosen.order_delivered_customer_date)
    groups = []
    for late, frame in chosen.groupby("late"):
        low, high = wilson(int(frame.low_score.sum()), len(frame))
        groups.append({"delivery": "С опозданием" if late else "Вовремя", "late": int(late),
                       "orders": len(frame), "people": frame.customer_unique_id.nunique(),
                       "mean_score": float(frame.score.mean()), "low_scores": int(frame.low_score.sum()),
                       "low_score_rate": float(frame.low_score.mean()), "low_ci_low": low, "low_ci_high": high,
                       "mean_delivery_days": float(frame.delivery_days.mean()),
                       "median_delivery_days": float(frame.delivery_days.median()),
                       "before_receipt_reviews": int((~frame.after_receipt).sum())})
    covariates = " + log_sales + log_items + category_count + C(customer_state) + C(primary_category) + C(month)"
    estimates = []
    for key, frame, formula in (
        ("raw", chosen, "score ~ late"),
        ("adjusted", chosen, "score ~ late" + covariates),
        ("after_receipt", chosen.loc[chosen.after_receipt], "score ~ late" + covariates),
        ("with_duration", chosen, "score ~ late + delivery_days" + covariates),
    ):
        model = smf.ols(formula, data=frame).fit(cov_type="cluster", cov_kwds={"groups": frame.customer_unique_id})
        row = coefficient(model, "late")
        row.update(model=key, formula=formula, clusters=frame.customer_unique_id.nunique(),
                   late_orders=int(frame.late.sum()), on_time_orders=int(frame.late.eq(0).sum()))
        duration=coefficient(model,"delivery_days") if key=="with_duration" else {}
        row.update(duration_estimate=duration.get("estimate"),duration_ci_low=duration.get("ci_low"),
                   duration_ci_high=duration.get("ci_high"))
        estimates.append(row)
        print(f"Delivery {key}: n={len(frame)}, late coefficient={row['estimate']:.4f}", flush=True)
    # Known delivery dates among reviewed and non-reviewed orders: selection check.
    review_coverage = []
    for late, frame in stable.loc[required_dates].groupby("delivery_late"):
        review_coverage.append({"late": bool(late), "orders": len(frame),
                               "reviewed": int(frame.latest_review_score.notna().sum()),
                               "review_rate": float(frame.latest_review_score.notna().mean())})
    bins = pd.cut(chosen.delivery_days, [0, 7, 14, 21, 30, float("inf")], right=False,
                  labels=["0–<7", "7–<14", "14–<21", "21–<30", "30+"])
    duration = chosen.assign(duration_band=bins).groupby(["duration_band", "late"], observed=True).agg(
        orders=("score", "size"), mean_score=("score", "mean"), low_score_rate=("low_score", "mean")).reset_index()
    chronology = {"stable_completed_orders": len(stable), "missing_or_invalid_necessary_dates": int((~required_dates).sum()),
        "missing_review_among_valid_dates": int((required_dates & stable.latest_review_score.isna()).sum()),
        "analyzed_orders": len(chosen), "analyzed_people": chosen.customer_unique_id.nunique(),
        "multiple_review_orders": int(chosen.review_count.gt(1).sum()),
        "latest_review_before_receipt": int((~chosen.after_receipt).sum()),
        "after_receipt_orders": int(chosen.after_receipt.sum()),
        "scope_start": config["stable_start"], "scope_end_exclusive": config["stable_end_exclusive"]}
    return {"funnel": chronology, "groups": groups, "models": estimates,
            "review_coverage": review_coverage, "duration_bands": duration.to_dict("records"),
            "after_receipt_groups": [{"late":int(key), "orders":len(group), "mean_score":float(group.score.mean())}
                for key,group in chosen.loc[chosen.after_receipt].groupby("late")]}
