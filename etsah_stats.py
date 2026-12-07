"""Pure numeric helpers for the intervention-effect builtins.

Means, sample variances, and square roots use ``decimal.Decimal``.
The two-sided Student t probability is the regularized incomplete beta

    P(|T| > |t|) = I_x(df/2, 1/2),  x = df / (df + t^2)

evaluated in float64 with the Lentz continued fraction (Numerical Recipes).
``student_t_crit(df)`` is the positive t whose two-sided probability is 0.05,
found by bisection until the probability is within 1e-12 of 0.05.
Those two results are returned as ``Decimal`` values of the float64 numbers.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

SMALL_SAMPLE_N = 6
_P_TARGET = 0.05
_BETA_EPS = 3e-14
_BETA_FPMIN = 1e-300
_BETA_ITERS = 200


def _as_float(value: Decimal | float | int) -> float:
    return float(value)


def _betacf(a: float, b: float, x: float) -> float:
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _BETA_FPMIN:
        d = _BETA_FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, _BETA_ITERS + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _BETA_FPMIN:
            d = _BETA_FPMIN
        c = 1.0 + aa / c
        if abs(c) < _BETA_FPMIN:
            c = _BETA_FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _BETA_FPMIN:
            d = _BETA_FPMIN
        c = 1.0 + aa / c
        if abs(c) < _BETA_FPMIN:
            c = _BETA_FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _BETA_EPS:
            return h
    return h


def regularized_incomplete_beta(x: float, a: float, b: float) -> float:
    """I_x(a, b) in float64. x is clamped to [0, 1]."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_beta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    if x < (a + 1.0) / (a + b + 2.0):
        front = math.exp(a * math.log(x) + b * math.log(1.0 - x) - ln_beta) / a
        return front * _betacf(a, b, x)
    front = math.exp(b * math.log(1.0 - x) + a * math.log(x) - ln_beta) / b
    return 1.0 - front * _betacf(b, a, 1.0 - x)


def student_t_p(t: Decimal | float, df: Decimal | float) -> Decimal:
    """Two-sided Student t probability. df must be positive."""
    df_f = _as_float(df)
    t_f = abs(_as_float(t))
    if df_f <= 0.0:
        raise ValueError("student_t_p requires df > 0")
    if t_f == 0.0:
        return Decimal(1)
    x = df_f / (df_f + t_f * t_f)
    p = regularized_incomplete_beta(x, df_f / 2.0, 0.5)
    return Decimal(format(p, ".17g"))


def student_t_crit(df: Decimal | float) -> Decimal:
    """Positive t with two-sided probability 0.05. Bisection to 1e-12."""
    df_f = _as_float(df)
    if df_f <= 0.0:
        raise ValueError("student_t_crit requires df > 0")
    lo = 0.0
    hi = 1.0
    while student_t_p(hi, df_f) > Decimal("0.05"):
        hi *= 2.0
        if hi > 1e6:
            break
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if student_t_p(mid, df_f) > Decimal(str(_P_TARGET)):
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return Decimal(format((lo + hi) / 2.0, ".17g"))


def decimal_sum(values: list[Decimal]) -> Decimal:
    total = Decimal(0)
    for value in values:
        total += value
    return total


def decimal_mean(values: list[Decimal]) -> Decimal:
    if not values:
        raise ValueError("mean requires at least one value")
    return decimal_sum(values) / Decimal(len(values))


def sample_variance(values: list[Decimal]) -> Decimal:
    """Unbiased sample variance, divisor n - 1."""
    n = len(values)
    if n < 2:
        raise ValueError("variance requires at least two values")
    center = decimal_mean(values)
    acc = Decimal(0)
    for value in values:
        delta = value - center
        acc += delta * delta
    return acc / Decimal(n - 1)


def decimal_sqrt(value: Decimal) -> Decimal:
    if value < 0:
        raise ValueError("sqrt of a negative number")
    return value.sqrt()


def _parse_date(value: Any) -> Optional[date]:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None
    if parsed.isoformat() != value:
        return None
    return parsed


def _reject_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _parse_number(value: Any) -> Optional[Decimal]:
    """A JSON number that is not a bool, NaN, or Infinity. None means null."""
    if value is None:
        return None
    if _reject_bool(value) or isinstance(value, str):
        raise ValueError("bad_number")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("bad_number")
        return Decimal(str(value))
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("bad_number")
        return value
    raise ValueError("bad_number")


def _window_bound(value: Any) -> Optional[int]:
    if value is None:
        return None
    if _reject_bool(value) or isinstance(value, str) or isinstance(value, float):
        raise ValueError("bad_window")
    if isinstance(value, int) and value >= 0:
        return value
    raise ValueError("bad_window")


def prepare_windows(payload: dict[str, Any]) -> dict[str, Any]:
    """Sort, reject duplicate dates, drop nulls, and cut calendar windows.

    ``pre`` is ``[start - pre_days, start - 1]`` when ``pre_days`` is set,
    otherwise every point strictly before ``start``. ``post`` is
    ``[start, start + post_days - 1]`` when ``post_days`` is set, otherwise
    every point on or after ``start``. Both ends are inclusive calendar days.
    There is no resampling. ``excluded`` counts null values inside those windows.
    """
    if not isinstance(payload, dict):
        return _error("bad_series")
    allowed = {"series", "start_date", "window"}
    if any(key not in allowed for key in payload):
        return _error("unknown_field")
    if "series" not in payload or "start_date" not in payload:
        return _error("missing_field")
    start = _parse_date(payload["start_date"])
    if start is None:
        return _error("bad_date")
    series = payload["series"]
    if not isinstance(series, list):
        return _error("bad_series")
    window = payload.get("window", {})
    if window is None or not isinstance(window, dict):
        return _error("bad_window")
    if any(key not in {"pre_days", "post_days"} for key in window):
        return _error("unknown_field")
    try:
        pre_days = _window_bound(window.get("pre_days"))
        post_days = _window_bound(window.get("post_days"))
    except ValueError as exc:
        return _error(str(exc))

    points: list[tuple[date, Optional[Decimal]]] = []
    seen: set[date] = set()
    for item in series:
        if not isinstance(item, dict):
            return _error("bad_series")
        if any(key not in {"date", "value"} for key in item):
            return _error("unknown_field")
        if "date" not in item or "value" not in item:
            return _error("missing_field")
        day = _parse_date(item["date"])
        if day is None:
            return _error("bad_date")
        if day in seen:
            return _error("duplicate_date")
        seen.add(day)
        try:
            number = _parse_number(item["value"])
        except ValueError as exc:
            return _error(str(exc))
        points.append((day, number))
    points.sort(key=lambda item: item[0])

    if pre_days is None:
        pre_lo = None
    else:
        pre_lo = start - timedelta(days=pre_days)
    pre_hi = start - timedelta(days=1)
    post_lo = start
    if post_days is None:
        post_hi = None
    else:
        post_hi = start + timedelta(days=post_days - 1)

    pre: list[Decimal] = []
    post: list[Decimal] = []
    excluded = 0
    for day, number in points:
        in_pre = (pre_lo is None or day >= pre_lo) and day <= pre_hi
        in_post = day >= post_lo and (post_hi is None or day <= post_hi)
        if not in_pre and not in_post:
            continue
        if number is None:
            excluded += 1
            continue
        if in_pre:
            pre.append(number)
        else:
            post.append(number)
    return {"error": "", "excluded": excluded, "pre": pre, "post": post}


def _error(code: str) -> dict[str, Any]:
    return {"error": code, "excluded": 0, "pre": [], "post": []}


def intervention_effect(payload: dict[str, Any]) -> dict[str, Any]:
    """Python oracle. The Welch formula here is independent of the Etsah flow."""
    cut = prepare_windows(payload)
    if cut["error"]:
        return _empty(cut["error"], 0)
    pre: list[Decimal] = cut["pre"]
    post: list[Decimal] = cut["post"]
    excluded = cut["excluded"]
    pre_n, post_n = len(pre), len(post)
    warnings = ["small_sample"] if pre_n < SMALL_SAMPLE_N or post_n < SMALL_SAMPLE_N else []
    if pre_n < 1 or post_n < 1:
        return _stats(excluded, pre_n, None, None, post_n, None, None, None, None, None, warnings, "insufficient_points")
    pre_mean = decimal_mean(pre)
    post_mean = decimal_mean(post)
    diff = post_mean - pre_mean
    rate, rate_reason = _rate(diff, pre_mean)
    if pre_n < 2 or post_n < 2:
        return _stats(
            excluded, pre_n, pre_mean, None, post_n, post_mean, None, diff, rate, rate_reason, warnings, "insufficient_points"
        )
    pre_var = sample_variance(pre)
    post_var = sample_variance(post)
    pre_sd = decimal_sqrt(pre_var)
    post_sd = decimal_sqrt(post_var)
    if pre_var == 0 and post_var == 0:
        return _stats(
            excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, "zero_variance"
        )
    se2 = pre_var / Decimal(pre_n) + post_var / Decimal(post_n)
    se = decimal_sqrt(se2)
    t_value = diff / se
    left = (pre_var / Decimal(pre_n)) ** 2 / Decimal(pre_n - 1)
    right = (post_var / Decimal(post_n)) ** 2 / Decimal(post_n - 1)
    df = (se2 * se2) / (left + right)
    p = student_t_p(t_value, df)
    crit = student_t_crit(df)
    half = crit * se
    label = "p<0.05" if p < Decimal("0.05") else "p>=0.05"
    return _stats(
        excluded,
        pre_n,
        pre_mean,
        pre_sd,
        post_n,
        post_mean,
        post_sd,
        diff,
        rate,
        rate_reason,
        warnings,
        None,
        t_value,
        df,
        p,
        diff - half,
        diff + half,
        label,
    )


def _rate(diff: Decimal, pre_mean: Decimal) -> tuple[Optional[Decimal], Optional[str]]:
    if pre_mean == 0:
        return None, "pre_mean_zero"
    return diff / abs(pre_mean) * Decimal(100), None


def _empty(error: str, excluded: int) -> dict[str, Any]:
    return _stats(excluded, 0, None, None, 0, None, None, None, None, None, [], None, error=error)


def _stats(
    excluded: int,
    pre_n: int,
    pre_mean: Optional[Decimal],
    pre_sd: Optional[Decimal],
    post_n: int,
    post_mean: Optional[Decimal],
    post_sd: Optional[Decimal],
    diff: Optional[Decimal],
    rate: Optional[Decimal],
    rate_reason: Optional[str],
    warnings: list[str],
    not_computed: Optional[str],
    t_value: Optional[Decimal] = None,
    df: Optional[Decimal] = None,
    p: Optional[Decimal] = None,
    ci_low: Optional[Decimal] = None,
    ci_high: Optional[Decimal] = None,
    label: Optional[str] = None,
    error: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "error": error,
        "excluded": excluded,
        "pre": {"n": pre_n, "mean": pre_mean, "sd": pre_sd},
        "post": {"n": post_n, "mean": post_mean, "sd": post_sd},
        "diff": diff,
        "change_rate_pct": rate,
        "change_rate_reason": rate_reason,
        "t": t_value,
        "df": df,
        "p": p,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "label": label,
        "not_computed": not_computed,
        "warnings": list(warnings),
    }
