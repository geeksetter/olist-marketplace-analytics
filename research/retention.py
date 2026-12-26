import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy.special import expit
from scipy.stats import chi2
from statsmodels.stats.multitest import multipletests

from research.statistics import wilson


def rates(frame):
    result = []
    for category, group in frame.groupby("index_category", observed=True):
        n, events = len(group), int(group.repeated_90.sum())
        low, high = wilson(events, n)
        after_events=int(group.repeat_90_after_day0.sum())
        after_low,after_high=wilson(after_events,n)
        result.append({"category": category, "customers": n, "repeaters_90": events,
            "rate_90": events/n, "ci_low": low, "ci_high": high,
            "after_day0_repeaters": after_events, "after_ci_low":after_low, "after_ci_high":after_high,
            "after_day0_rate": float(group.repeat_90_after_day0.mean()),
            "same_category_repeaters": int(group.same_category_90.sum()),
            "same_category_rate": float(group.same_category_90.mean())})
    return sorted(result, key=lambda row: (-row["customers"], row["category"]))


def fit_comparison(eligible, outcome, major):
    controls = "C(cohort_month) + C(customer_state) + log_sales + np.log1p(index_items) + index_category_count"
    formula = outcome + " ~ C(model_category) + " + controls
    model = smf.glm(formula, data=eligible, family=sm.families.Binomial()).fit(cov_type="HC1", maxiter=100)
    reduced = smf.glm(outcome + " ~ " + controls, data=eligible, family=sm.families.Binomial()).fit(maxiter=100)
    statistic, df = float(2*(model.llf-reduced.llf)), int(model.df_model-reduced.df_model)
    names = model.model.exog_names
    columns = [i for i, name in enumerate(names) if name.startswith("C(model_category)")]
    exog = model.model.exog
    nuisance = exog @ model.params.to_numpy() - exog[:, columns] @ model.params.to_numpy()[columns]
    covariance = model.cov_params().to_numpy()
    standardized, gradients = [], {}
    terms = [name for name in names if name.startswith("C(model_category)")]
    holm = dict(zip(terms, multipletests(model.pvalues.loc[terms].to_numpy(), method="holm")[1]))
    for category in major:
        term = f"C(model_category)[T.{category}]"
        coefficient = float(model.params.get(term, 0))
        predicted = expit(nuisance + coefficient)
        derivative = predicted*(1-predicted)
        gradient = exog.T @ derivative / len(eligible)
        gradient[columns] = 0
        if term in names:
            gradient[names.index(term)] = derivative.mean()
        gradients[category] = gradient
        estimate = float(predicted.mean())
        se = float(np.sqrt(gradient @ covariance @ gradient))
        standardized.append({"category": category, "standardized_rate": estimate,
            "ci_low": max(0.,estimate-1.96*se), "ci_high": min(1.,estimate+1.96*se),
            "odds_ratio_vs_largest": float(np.exp(coefficient)),
            "holm_p_vs_largest": float(holm[term]) if term in holm else None})
    first, second = major[:2]
    standardized_map = {row["category"]: row for row in standardized}
    difference = standardized_map[second]["standardized_rate"] - standardized_map[first]["standardized_rate"]
    grad_difference = gradients[second] - gradients[first]
    difference_se = float(np.sqrt(grad_difference @ covariance @ grad_difference))
    return standardized, {"formula": formula, "converged": bool(model.converged), "n": len(eligible),
        "reference_category": first, "lr_statistic": statistic, "lr_df": df,
        "omnibus_p_value": float(chi2.sf(statistic,df)),
        "standardization_population": "all eligible people; same first-month, state, value and basket distribution",
        "illustrative_pair": {"first": first, "second": second, "second_minus_first": difference,
                             "ci_low": difference-1.96*difference_se, "ci_high": difference+1.96*difference_se}}


def analyze(cohorts, config):
    eligible = cohorts.loc[cohorts.start_eligible & cohorts.mature_90].copy()
    if eligible.empty:
        raise ValueError("No mature cohorts")
    eligible["repeated_90"] = eligible.repeat_orders_90.gt(0).astype(int)
    eligible["repeat_90_after_day0"] = eligible.repeat_90_after_day0.astype(int)
    category_rates = rates(eligible)
    major = [row["category"] for row in category_rates if row["customers"] >= config["minimum_category_customers"]]
    if len(major) < 2:
        raise ValueError("Too few sufficiently sized categories for comparison")
    eligible["model_category"] = pd.Categorical(eligible.index_category.where(eligible.index_category.isin(major), "__other__"),
        categories=major + ["__other__"])
    eligible["cohort_month"] = eligible.index_at.dt.strftime("%Y-%m").astype(object)
    eligible["customer_state"] = eligible.customer_state.astype(object)
    eligible["log_sales"] = np.log1p(eligible.index_sales_brl.astype(float))
    standardized, model_info = fit_comparison(eligible, "repeated_90", major)
    after_standardized, after_model = fit_comparison(eligible, "repeat_90_after_day0", major)
    mature120 = eligible.loc[eligible.mature_120]
    overall_low, overall_high = wilson(int(eligible.repeated_90.sum()), len(eligible))
    counts = {"observed_people": len(cohorts), "first_purchase_before_start": int((~cohorts.start_eligible).sum()),
        "insufficient_90_day_followup_after_start": int((cohorts.start_eligible & ~cohorts.mature_90).sum()),
        "eligible_people": len(eligible), "repeaters_90": int(eligible.repeated_90.sum()),
        "rate_90": float(eligible.repeated_90.mean()), "rate_ci_low": overall_low, "rate_ci_high": overall_high,
        "first_index_at": eligible.index_at.min().isoformat(), "last_index_at": eligible.index_at.max().isoformat(),
        "after_day0_repeaters": int(eligible.repeat_90_after_day0.sum()),
        "after_day0_rate": float(eligible.repeat_90_after_day0.mean()),
        "same_category_repeaters": int(eligible.same_category_90.sum()),
        "same_category_rate": float(eligible.same_category_90.mean()),
        "major_categories": len(major), "major_category_people": int(eligible.model_category.ne("__other__").sum()),
        "people_in_first_orders_with_multiple_categories": int(eligible.index_category_count.gt(1).sum())}
    monthly = eligible.groupby("cohort_month").agg(customers=("repeated_90","size"),
        repeaters=("repeated_90","sum"), rate=("repeated_90","mean")).reset_index()
    print(f"Retention: mature n={len(eligible)}, repeats={counts['repeaters_90']}, omnibus p={model_info['omnibus_p_value']:.5g}; after day0 p={after_model['omnibus_p_value']:.5g}", flush=True)
    return {"funnel": counts, "category_rates": category_rates, "standardized": standardized,
        "model": model_info,
        "after_day0_model": {"standardized":after_standardized,"model":after_model},
        "same_population_90_vs_120": {"people": len(mature120),
             "repeaters_90": int(mature120.repeated_90.sum()),
             "repeaters_120": int(mature120.repeat_orders_120.gt(0).sum()),
             "rate_90": float(mature120.repeated_90.mean()), "rate_120": float(mature120.repeat_orders_120.gt(0).mean())},
        "monthly_cohorts": monthly.to_dict("records")}
