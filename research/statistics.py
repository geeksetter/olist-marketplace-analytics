"""Small, explicit statistical helpers. No random seed or hidden sampling."""

import numpy as np
from scipy.stats import norm


def wilson(successes, n, confidence=.95):
    if not n:
        return None, None
    z = norm.ppf(1 - (1 - confidence) / 2)
    p = successes / n
    denominator = 1 + z*z/n
    center = (p + z*z/(2*n)) / denominator
    radius = z * np.sqrt(p*(1-p)/n + z*z/(4*n*n)) / denominator
    return float(center - radius), float(center + radius)


def coefficient(model, term):
    low, high = model.conf_int().loc[term]
    return {"estimate": float(model.params[term]), "se": float(model.bse[term]),
            "ci_low": float(low), "ci_high": float(high), "p_value": float(model.pvalues[term]),
            "n": int(model.nobs)}


def decimal_sum(series):
    from decimal import Decimal
    return sum((value for value in series if value is not None), Decimal(0))
