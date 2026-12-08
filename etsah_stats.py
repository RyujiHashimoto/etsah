"""Pure numeric helpers for the intervention-effect builtins.

Means, sample variances, and square roots use ``decimal.Decimal``.
The two-sided Student t probability is the regularized incomplete beta

    P(|T| > |t|) = I_x(df/2, 1/2),  x = df / (df + t^2)

evaluated in float64 with the Lentz continued fraction (Numerical Recipes).
The beta argument is formed in log space so a huge finite t does not overflow
to a reported probability of 0. ``student_t_crit(df)`` is the positive t whose
two-sided probability is 0.05. The bracket is widened until the upper end is
at most 0.05, then bisected. If that bracket cannot be formed, it raises.
Those two results are returned as ``Decimal`` values.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

SMALL_SAMPLE_N = 6
FEW_POINTS_N = 3
LOW_COUNT_TOTAL = 10

REASON_TEXT = {
    "few_points": "前後のどちらかが3点未満です",
    "missing_month": "使用範囲に欠月があります",
    "other_initiative": "前後の窓に他の施策の開始日が重なります",
    "data_source_change": "使用範囲にデータ源の変更日があります",
    "low_count": "件数の合計が前後のどちらかで10未満です",
    "opposite_change": "トレンド調整後の変化は想定と逆方向です",
    "within_noise": "トレンド調整後の差は残差の2倍以内です",
    "trend_unavailable": "事前の横軸が同じ値だけで、トレンドを推定できません",
}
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


def _decimal_from_exp(natural_log: float) -> Decimal:
    """Decimal value of exp(natural_log), including results that underflow float64."""
    log10 = natural_log / math.log(10.0)
    power = math.floor(log10)
    mantissa = 10.0 ** (log10 - power)
    return Decimal(f"{mantissa:.16e}") * (Decimal(10) ** int(power))


def _log_beta_x(t_abs: float, df: float) -> float:
    """log(df / (df + t^2)) without squaring a huge t into infinity."""
    if t_abs == 0.0:
        return 0.0
    log_t = math.log(t_abs)
    # t^2 / df overflows float when 2*log(t) - log(df) is large.
    if 2.0 * log_t - math.log(df) > 700.0:
        return math.log(df) - 2.0 * log_t
    return -math.log1p((t_abs * t_abs) / df)


def student_t_p(t: Decimal | float, df: Decimal | float) -> Decimal:
    """Two-sided Student t probability. df must be positive.

    The usual beta argument ``df / (df + t^2)`` is computed in log space so a
    huge but finite t does not overflow to a reported probability of 0.
    """
    df_f = _as_float(df)
    t_f = abs(_as_float(t))
    if df_f <= 0.0 or not math.isfinite(df_f) or not math.isfinite(t_f):
        raise ValueError("student_t_p requires finite df > 0 and a finite t")
    if t_f == 0.0:
        return Decimal(1)
    log_x = _log_beta_x(t_f, df_f)
    a = df_f / 2.0
    if log_x < -700.0:
        # I_x(a, 1/2) ~ x^a / (a * B(a, 1/2)) when x is too small for float.
        log_beta = math.lgamma(a) + math.lgamma(0.5) - math.lgamma(a + 0.5)
        return _decimal_from_exp(a * log_x - math.log(a) - log_beta)
    x = math.exp(log_x)
    p = regularized_incomplete_beta(x, a, 0.5)
    if not math.isfinite(p):
        raise ValueError("student_t_p did not converge")
    return Decimal(format(p, ".17g"))


def student_t_crit(df: Decimal | float) -> Decimal:
    """Positive t with two-sided probability 0.05. Bisection to 1e-12.

    The search expands the upper bound until the probability is at most 0.05.
    If that bracket cannot be formed, this raises instead of returning a
    factor that does not give 95% coverage.
    """
    df_f = _as_float(df)
    if df_f <= 0.0 or not math.isfinite(df_f):
        raise ValueError("student_t_crit requires finite df > 0")
    lo = 0.0
    hi = 1.0
    while student_t_p(hi, df_f) > Decimal("0.05"):
        if hi > 1e300:
            raise ValueError("student_t_crit could not bracket a two-sided probability of 0.05")
        hi *= 2.0
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if student_t_p(mid, df_f) > Decimal(str(_P_TARGET)):
            lo = mid
        else:
            hi = mid
        if hi - lo <= max(1e-12, abs(hi) * 1e-12):
            break
    crit = (lo + hi) / 2.0
    residual = abs(student_t_p(crit, df_f) - Decimal("0.05"))
    if residual > Decimal("1e-6"):
        raise ValueError("student_t_crit did not reach a two-sided probability of 0.05")
    return Decimal(format(crit, ".17g"))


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
    """Unbiased sample variance, divisor n - 1.

    Values are shifted by the first observation before the mean is subtracted,
    so identical large decimals stay exactly zero instead of picking up a
    rounding residue from the center.
    """
    n = len(values)
    if n < 2:
        raise ValueError("variance requires at least two values")
    origin = values[0]
    shifted = [value - origin for value in values]
    center = decimal_mean(shifted)
    acc = Decimal(0)
    for value in shifted:
        delta = value - center
        acc += delta * delta
    return acc / Decimal(n - 1)


def reason_codes(
    few: bool,
    missing: bool,
    overlap: bool,
    source_change: bool,
    low_count: bool,
    opposite: bool,
    within: bool,
    trend: bool,
) -> list[str]:
    """Reason codes in a fixed order. The flow decides which flags are true."""
    codes: list[str] = []
    if few:
        codes.append("few_points")
    if missing:
        codes.append("missing_month")
    if overlap:
        codes.append("other_initiative")
    if source_change:
        codes.append("data_source_change")
    if low_count:
        codes.append("low_count")
    if opposite:
        codes.append("opposite_change")
    if within:
        codes.append("within_noise")
    if trend:
        codes.append("trend_unavailable")
    return codes


def public_reasons(codes: list[str]) -> list[dict[str, str]]:
    return [{"code": code, "text": REASON_TEXT[code]} for code in codes]


def least_squares(
    xs: list[Decimal], ys: list[Decimal], post_xs: list[Decimal]
) -> dict[str, Any]:
    """Ordinary least squares of y on x, and the mean projection on post_xs.

    ``residual_sd`` uses divisor ``n - 2`` and is meaningful only when ``n >= 3``
    (``has_sd``). ``available`` is false when every pre x is the same value, so
    the line is not identified. The numbers are then zero and the caller keeps
    the raw result with ``trend_adjusted`` null. The flow computes ``B - P``
    and the change rate itself when the fit is available.
    """
    n = len(xs)
    if n < 2 or n != len(ys) or not post_xs:
        raise ValueError("least_squares requires two pre points and one post x")
    sx = decimal_sum(xs)
    sy = decimal_sum(ys)
    sxx = decimal_sum([x * x for x in xs])
    sxy = decimal_sum([x * y for x, y in zip(xs, ys)])
    den = Decimal(n) * sxx - sx * sx
    if den == 0:
        return {
            "slope": Decimal(0),
            "intercept": Decimal(0),
            "projected_mean": Decimal(0),
            "residual_sd": Decimal(0),
            "has_sd": False,
            "available": False,
        }
    slope = (Decimal(n) * sxy - sx * sy) / den
    intercept = (sy - slope * sx) / Decimal(n)
    sse = Decimal(0)
    for x, y in zip(xs, ys):
        resid = y - (intercept + slope * x)
        sse += resid * resid
    has_sd = n >= 3
    residual = decimal_sqrt(sse / Decimal(n - 2)) if has_sd else Decimal(0)
    projected = [intercept + slope * x for x in post_xs]
    return {
        "slope": slope,
        "intercept": intercept,
        "projected_mean": decimal_mean(projected),
        "residual_sd": residual,
        "has_sd": has_sd,
        "available": True,
    }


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


def _add_months(day: date, count: int) -> date:
    index = day.year * 12 + (day.month - 1) + count
    year, month0 = divmod(index, 12)
    return date(year, month0 + 1, 1)


def _month_offset(day: date, start: date) -> Decimal:
    return Decimal((day.year - start.year) * 12 + (day.month - start.month))


def _months_between(lo: date, hi: date) -> list[date]:
    out: list[date] = []
    cur = lo
    while cur <= hi:
        out.append(cur)
        cur = _add_months(cur, 1)
    return out


def _overlaps_feb_apr(lo: date, hi: date) -> bool:
    if hi < lo:
        return False
    for year in range(lo.year, hi.year + 1):
        if lo <= date(year, 4, 30) and hi >= date(year, 2, 1):
            return True
    return False


def _parse_date_list(value: Any) -> list[date]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError("bad_series")
    out: list[date] = []
    for item in value:
        day = _parse_date(item)
        if day is None:
            raise ValueError("bad_date")
        out.append(day)
    return out


def _choice(value: Any, allowed: set[str], code: str, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(code)
    return value


def prepare_windows(payload: dict[str, Any]) -> dict[str, Any]:
    """Sort, reject duplicate dates, drop nulls, and cut the window.

    ``granularity`` is ``day`` (default) or ``month``. Daily windows use
    ``window.pre_days`` and ``window.post_days``. Monthly windows use
    ``window.pre_months`` and ``window.post_months``, and every series date
    must be the first of a month. A count of ``-1`` on the Etsah side means
    the JSON omitted that bound.

    Daily ``pre`` is ``[start - pre_days, start - 1]`` and ``post`` is
    ``[start, start + post_days - 1]``. Monthly ``pre`` is the
    ``pre_months`` month-starts before ``start``, and ``post`` is ``start``
    plus the next ``post_months - 1`` month-starts. Ends are inclusive.
    Omitted bounds keep every point on that side of ``start``. There is no
    resampling. ``excluded`` counts nulls inside the windows. ``missing_months``
    lists month-starts inside the used range that have no row.
    """
    if not isinstance(payload, dict):
        return _error("bad_series")
    allowed = {
        "series",
        "start_date",
        "window",
        "granularity",
        "other_initiative_starts",
        "data_source_change_dates",
        "kpi_kind",
        "expected_direction",
    }
    if any(key not in allowed for key in payload):
        return _error("unknown_field")
    if "series" not in payload or "start_date" not in payload:
        return _error("missing_field")
    try:
        granularity = _choice(payload.get("granularity", "day"), {"day", "month"}, "bad_granularity", "day")
        _choice(payload.get("kpi_kind", ""), {"", "count"}, "bad_kpi", "")
        _choice(payload.get("expected_direction", ""), {"", "up", "down"}, "bad_direction", "")
        initiatives = _parse_date_list(payload.get("other_initiative_starts"))
        source_changes = _parse_date_list(payload.get("data_source_change_dates"))
    except ValueError as exc:
        return _error(str(exc))
    start = _parse_date(payload["start_date"])
    if start is None:
        return _error("bad_date")
    if granularity == "month" and start.day != 1:
        return _error("not_month_start")
    series = payload["series"]
    if not isinstance(series, list):
        return _error("bad_series")
    window = payload.get("window", {})
    if window is None or not isinstance(window, dict):
        return _error("bad_window")
    if granularity == "month":
        window_keys = {"pre_months", "post_months"}
    else:
        window_keys = {"pre_days", "post_days"}
    if any(key not in window_keys for key in window):
        return _error("bad_window")
    try:
        pre_bound = _window_bound(window.get("pre_months" if granularity == "month" else "pre_days"))
        post_bound = _window_bound(window.get("post_months" if granularity == "month" else "post_days"))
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
        if granularity == "month" and day.day != 1:
            return _error("not_month_start")
        if day in seen:
            return _error("duplicate_date")
        seen.add(day)
        try:
            number = _parse_number(item["value"])
        except ValueError as exc:
            return _error(str(exc))
        points.append((day, number))
    points.sort(key=lambda item: item[0])

    if granularity == "month":
        pre_lo = None if pre_bound is None else _add_months(start, -pre_bound)
        pre_hi = _add_months(start, -1)
        post_lo = start
        post_hi = None if post_bound is None else _add_months(start, post_bound - 1)
    else:
        pre_lo = None if pre_bound is None else start - timedelta(days=pre_bound)
        pre_hi = start - timedelta(days=1)
        post_lo = start
        post_hi = None if post_bound is None else start + timedelta(days=post_bound - 1)

    pre: list[Decimal] = []
    post: list[Decimal] = []
    pre_x: list[Decimal] = []
    post_x: list[Decimal] = []
    pre_dates: list[date] = []
    post_dates: list[date] = []
    excluded = 0
    for day, number in points:
        in_pre = (pre_lo is None or day >= pre_lo) and day <= pre_hi
        in_post = day >= post_lo and (post_hi is None or day <= post_hi)
        if not in_pre and not in_post:
            continue
        offset = _month_offset(day, start) if granularity == "month" else Decimal((day - start).days)
        if in_pre:
            pre_dates.append(day)
        else:
            post_dates.append(day)
        if number is None:
            excluded += 1
            continue
        if in_pre:
            pre.append(number)
            pre_x.append(offset)
        else:
            post.append(number)
            post_x.append(offset)

    def _span(lo: Optional[date], hi: date, seen_dates: list[date], bounded_hi: Optional[date]) -> Optional[tuple[date, date]]:
        span_lo = lo if lo is not None else (min(seen_dates) if seen_dates else None)
        span_hi = bounded_hi if bounded_hi is not None else (max(seen_dates) if seen_dates else None)
        if span_lo is None or span_hi is None or span_hi < span_lo:
            return None
        return span_lo, span_hi

    pre_span = _span(pre_lo, pre_hi, pre_dates, pre_hi if pre_bound is not None else None)
    post_span = _span(post_lo, post_lo, post_dates, post_hi)
    if granularity == "month":
        def _cover_month(span: Optional[tuple[date, date]]) -> Optional[tuple[date, date]]:
            if span is None:
                return None
            lo, hi = span
            if hi.day == 1:
                hi = _add_months(hi, 1) - timedelta(days=1)
            return lo, hi

        pre_span = _cover_month(pre_span)
        post_span = _cover_month(post_span)
    spans = [span for span in (pre_span, post_span) if span is not None]
    present = set(pre_dates) | set(post_dates)
    missing: list[str] = []
    if granularity == "month":
        for lo, hi in spans:
            for month in _months_between(lo, hi):
                if month not in present:
                    missing.append(month.isoformat())

    def _inside(days: list[date]) -> list[str]:
        found = [day.isoformat() for day in days if any(lo <= day <= hi for lo, hi in spans)]
        return sorted(set(found))

    seasonal = any(_overlaps_feb_apr(lo, hi) for lo, hi in spans)
    return {
        "error": "",
        "excluded": excluded,
        "pre": pre,
        "post": post,
        "pre_x": pre_x,
        "post_x": post_x,
        "missing": bool(missing),
        "overlap": bool(_inside(initiatives)),
        "source_change": bool(_inside(source_changes)),
        "seasonal": seasonal,
        "missing_months": missing,
        "overlap_dates": _inside(initiatives),
        "source_change_dates": _inside(source_changes),
    }


def _error(code: str) -> dict[str, Any]:
    return {
        "error": code,
        "excluded": 0,
        "pre": [],
        "post": [],
        "pre_x": [],
        "post_x": [],
        "missing": False,
        "overlap": False,
        "source_change": False,
        "seasonal": False,
        "missing_months": [],
        "overlap_dates": [],
        "source_change_dates": [],
    }


def _warnings(pre_n: int, post_n: int, seasonal: bool) -> list[str]:
    found: list[str] = []
    if pre_n < SMALL_SAMPLE_N or post_n < SMALL_SAMPLE_N:
        found.append("small_sample")
    if seasonal:
        found.append("seasonal_window")
    return found


def _low_count(payload: dict[str, Any], pre: list[Decimal], post: list[Decimal]) -> bool:
    if payload.get("kpi_kind") != "count":
        return False
    return decimal_sum(pre) < LOW_COUNT_TOTAL or decimal_sum(post) < LOW_COUNT_TOTAL


def _verdict(
    payload: dict[str, Any],
    pre_n: int,
    post_n: int,
    cut: dict[str, Any],
    pre: list[Decimal],
    post: list[Decimal],
    fit: Optional[dict[str, Any]],
    post_mean: Optional[Decimal],
) -> tuple[str, list[str]]:
    few = pre_n < FEW_POINTS_N or post_n < FEW_POINTS_N
    trend = fit is not None and not fit["available"]
    blocked = few or cut["missing"] or cut["overlap"] or cut["source_change"] or _low_count(payload, pre, post)
    if trend or blocked or fit is None or not fit["has_sd"] or post_mean is None:
        return "insufficient_data", reason_codes(
            few, cut["missing"], cut["overlap"], cut["source_change"], _low_count(payload, pre, post), False, False, trend
        )
    adj = post_mean - fit["projected_mean"]
    residual = fit["residual_sd"]
    big = (residual == 0 and adj != 0) or abs(adj) > residual * 2
    direction = payload.get("expected_direction") or ""
    matches = (direction == "up" and adj > 0) or (direction == "down" and adj < 0) or (direction == "" and adj != 0)
    opposite = (direction == "up" and adj < 0) or (direction == "down" and adj > 0)
    if big and matches:
        return "effect", []
    if big and opposite:
        return "no_effect", reason_codes(False, False, False, False, False, True, False, False)
    return "no_effect", reason_codes(False, False, False, False, False, False, True, False)


def _fit_or_none(cut: dict[str, Any], pre_n: int, post_n: int) -> Optional[dict[str, Any]]:
    if pre_n < 2 or post_n < 1:
        return None
    return least_squares(cut["pre_x"], cut["pre"], cut["post_x"])


def intervention_effect(payload: dict[str, Any]) -> dict[str, Any]:
    """Python oracle. The Welch formula here is independent of the Etsah flow."""
    cut = prepare_windows(payload)
    if cut["error"]:
        return _empty(cut["error"], 0)
    pre: list[Decimal] = cut["pre"]
    post: list[Decimal] = cut["post"]
    excluded = cut["excluded"]
    pre_n, post_n = len(pre), len(post)
    warnings = _warnings(pre_n, post_n, cut["seasonal"])
    fit = _fit_or_none(cut, pre_n, post_n)
    if pre_n < 1 or post_n < 1:
        verdict, reasons = _verdict(payload, pre_n, post_n, cut, pre, post, None, None)
        return _stats(
            excluded, pre_n, None, None, post_n, None, None, None, None, None, warnings, "insufficient_points",
            verdict=verdict, reasons=reasons, fit=None, cut=cut,
        )
    pre_mean = decimal_mean(pre)
    post_mean = decimal_mean(post)
    diff = post_mean - pre_mean
    rate, rate_reason = _rate(diff, pre_mean)
    verdict, reasons = _verdict(payload, pre_n, post_n, cut, pre, post, fit, post_mean)
    if pre_n < 2 or post_n < 2:
        return _stats(
            excluded, pre_n, pre_mean, None, post_n, post_mean, None, diff, rate, rate_reason, warnings, "insufficient_points",
            verdict=verdict, reasons=reasons, fit=fit, cut=cut,
        )
    pre_var = sample_variance(pre)
    post_var = sample_variance(post)
    pre_sd = decimal_sqrt(pre_var)
    post_sd = decimal_sqrt(post_var)
    if pre_var == 0 and post_var == 0:
        return _stats(
            excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, "zero_variance",
            verdict=verdict, reasons=reasons, fit=fit, cut=cut,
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
        excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, None,
        t_value, df, p, diff - half, diff + half, label,
        verdict=verdict, reasons=reasons, fit=fit, cut=cut,
    )


def _rate(diff: Decimal, pre_mean: Decimal) -> tuple[Optional[Decimal], Optional[str]]:
    if pre_mean == 0:
        return None, "pre_mean_zero"
    return diff / abs(pre_mean) * Decimal(100), None


def _empty(error: str, excluded: int) -> dict[str, Any]:
    return _stats(excluded, 0, None, None, 0, None, None, None, None, None, [], None, error=error)


def _trend_public(
    fit: Optional[dict[str, Any]], post_mean: Optional[Decimal]
) -> dict[str, Any]:
    if fit is None or post_mean is None or not fit["available"]:
        return {
            "slope": None,
            "intercept": None,
            "projected_post_mean": None,
            "diff": None,
            "change_rate_pct": None,
            "change_rate_reason": None,
            "residual_sd": None,
        }
    projected = fit["projected_mean"]
    adj = post_mean - projected
    if projected == 0:
        rate, reason = None, "projected_mean_zero"
    else:
        rate, reason = adj / abs(projected) * Decimal(100), None
    return {
        "slope": fit["slope"],
        "intercept": fit["intercept"],
        "projected_post_mean": projected,
        "diff": adj,
        "change_rate_pct": rate,
        "change_rate_reason": reason,
        "residual_sd": fit["residual_sd"] if fit["has_sd"] else None,
    }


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
    verdict: Optional[str] = None,
    reasons: Optional[list[str]] = None,
    fit: Optional[dict[str, Any]] = None,
    cut: Optional[dict[str, Any]] = None,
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
        "verdict": verdict,
        "reasons": public_reasons(reasons or []),
        "missing_months": list(cut["missing_months"]) if cut else [],
        "overlap_dates": list(cut["overlap_dates"]) if cut else [],
        "source_change_dates": list(cut["source_change_dates"]) if cut else [],
        "trend_adjusted": _trend_public(fit, post_mean),
    }
