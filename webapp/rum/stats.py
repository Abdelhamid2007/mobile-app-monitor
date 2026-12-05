"""Percentiles of the RUM API: linear interpolation between closest ranks (NumPy's default,
statistics.quantiles(method="inclusive"))."""
import math


def percentile(values, p):
    """p in [0, 100]; None for an empty list."""
    xs = sorted(v for v in values if v is not None)
    if not xs:
        return None
    if len(xs) == 1:
        return float(xs[0])
    k = (len(xs) - 1) * p / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return float(xs[lo] + (xs[hi] - xs[lo]) * (k - lo))


def summary(values):
    xs = [v for v in values if v is not None]
    return {"count": len(xs), "p50": percentile(xs, 50), "p75": percentile(xs, 75), "p95": percentile(xs, 95)}
