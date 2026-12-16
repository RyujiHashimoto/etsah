"""Evaluate a pure Etsah flow that uses the numeric builtins.

The checker does not run this. ``run_intervention`` evaluates
``intervention_effect`` in ``examples/intervention_effect.etsah``.
``prepare_windows`` is the one list builtin: Etsah has no loop, so the
calendar cut, sort, and null drop live here. Means, the Welch formula,
the change rate, and the small-sample warning are the flow.
"""
from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

import etsah_stats
from etsah import Expr, Parser, Program, Stmt


class EvalError(Exception):
    pass


class _MissingSeries:
    """Placeholder for a payload series that is not a list.

    ``_bind_inputs`` puts this object in the flow environment. ``_prepare``
    restores the original value only when it receives this same object, so a
    list the flow computed is not replaced by the malformed payload.
    """


_MISSING_SERIES = _MissingSeries()


def _dec(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or value is None:
        raise EvalError(f"not a number: {value!r}")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    raise EvalError(f"not a number: {value!r}")


def _fit_from_flow(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not raw.get("has_fit"):
        return None
    return {
        "slope": _dec(raw["slope"]),
        "intercept": _dec(raw["intercept"]),
        "projected_mean": _dec(raw["projected"]),
        "residual_sd": _dec(raw["residual_sd"]),
        "has_sd": bool(raw.get("has_sd")),
        "available": True,
    }


def _public_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Turn the flow's packed record into the oracle's null-able shape."""
    error = raw.get("error") or None
    stats = raw.get("stats") or "none"
    warnings = list(raw.get("warnings") or [])
    reasons = list(raw.get("reasons") or [])
    verdict = raw.get("verdict") or None
    fit = _fit_from_flow(raw)
    lists = {
        "missing_months": list(raw.get("missing_months") or []),
        "overlap_dates": list(raw.get("overlap_dates") or []),
        "source_change_dates": list(raw.get("source_change_dates") or []),
    }
    if error:
        return etsah_stats._empty(error, 0)
    pre_n = int(raw["pre_n"])
    post_n = int(raw["post_n"])
    excluded = int(raw["excluded"])
    not_computed = raw.get("not_computed") or None
    if stats == "none":
        return etsah_stats._stats(
            excluded, pre_n, None, None, post_n, None, None, None, None, None, warnings, not_computed,
            verdict=verdict, reasons=reasons, fit=None, cut=lists,
        )
    pre_mean = _dec(raw["pre_mean"])
    post_mean = _dec(raw["post_mean"])
    diff = _dec(raw["diff"])
    rate = None if raw.get("change_rate_reason") else _dec(raw["change_rate_pct"])
    rate_reason = raw.get("change_rate_reason") or None
    common = dict(verdict=verdict, reasons=reasons, fit=fit, cut=lists)
    if stats == "means":
        return etsah_stats._stats(
            excluded, pre_n, pre_mean, None, post_n, post_mean, None, diff, rate, rate_reason, warnings, not_computed,
            **common,
        )
    pre_sd = _dec(raw["pre_sd"])
    post_sd = _dec(raw["post_sd"])
    if stats == "zero_variance":
        return etsah_stats._stats(
            excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, not_computed,
            **common,
        )
    return etsah_stats._stats(
        excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, None,
        _dec(raw["t"]), _dec(raw["df"]), _dec(raw["p"]), _dec(raw["ci_low"]), _dec(raw["ci_high"]),
        raw.get("label") or None, **common,
    )


class Interpreter:
    def __init__(self, program: Program, payload: dict[str, Any]):
        self.program = program
        self.payload = payload
        self.ops = {op.name: op for op in program.ops}

    def call(self, name: str, args: list[Any]) -> Any:
        # A declared operation wins, including one that reuses a builtin name.
        user = self.ops.get(name)
        if user is not None:
            return self._call_user(user, args)
        if name == "length":
            return len(args[0])
        if name == "sum":
            return etsah_stats.decimal_sum(args[0])
        if name == "mean":
            return etsah_stats.decimal_mean(args[0])
        if name == "variance":
            return etsah_stats.sample_variance(args[0])
        if name == "sqrt":
            return etsah_stats.decimal_sqrt(_dec(args[0]))
        if name == "abs":
            return abs(_dec(args[0]))
        if name == "student_t_p":
            return etsah_stats.student_t_p(_dec(args[0]), _dec(args[1]))
        if name == "student_t_crit":
            return etsah_stats.student_t_crit(_dec(args[0]))
        if name == "warn_list":
            return [args[1]] if args[0] else []
        if name == "concat":
            return list(args[0]) + list(args[1])
        if name == "reason_codes":
            return etsah_stats.reason_codes(*args)
        if name == "least_squares":
            return etsah_stats.least_squares(args[0], args[1], args[2])
        if name == "prepare_windows":
            return self._prepare(args)
        raise EvalError(f"cannot evaluate {name}")

    def _call_user(self, op: Any, args: list[Any]) -> Any:
        if len(args) != len(op.params):
            raise EvalError(f"{op.name} expects {len(op.params)} argument(s), got {len(args)}")
        if op.native:
            # effect_report only packs values the flow already computed.
            if op.name == "effect_report" and not op.effects and op.impl is None:
                return {param: value for (param, _typ), value in zip(op.params, args)}
            raise EvalError(f"cannot evaluate native operation {op.name}")
        if op.impl is None:
            raise EvalError(f"operation {op.name} has no implementation")
        env = {param: value for (param, _typ), value in zip(op.params, args)}
        return self.eval_expr(op.impl, env)

    def _prepare(self, args: list[Any]) -> dict[str, Any]:
        """Cut the window from the arguments the flow passed.

        Other-initiative dates and data-source dates are not flow arguments.
        An unreadable start date or an unknown key on the original input is
        still an input error.
        """
        series, start, pre_count, post_count, granularity, kpi_kind, direction = args
        raw = self.payload
        if not isinstance(raw, dict):
            return etsah_stats._error("bad_series")
        if any(key not in _PAYLOAD_KEYS for key in raw):
            return etsah_stats._error("unknown_field")
        if "series" not in raw or "start_date" not in raw:
            return etsah_stats._error("missing_field")
        if etsah_stats._parse_date(raw.get("start_date")) is None:
            return etsah_stats._error("bad_date")
        window_error = _raw_window_error(raw, granularity)
        if window_error:
            return etsah_stats._error(window_error)
        # The binder forwards _MISSING_SERIES when the payload series is not a
        # list. Restore that invalid value so prepare_windows still reports
        # bad_series. Any other list is the one the flow passed.
        if series is _MISSING_SERIES:
            series = raw.get("series")
        built: dict[str, Any] = {"series": series, "start_date": _date_text(start)}
        if isinstance(granularity, str) and granularity:
            built["granularity"] = granularity
        elif granularity not in ("", None):
            built["granularity"] = granularity
        if kpi_kind:
            built["kpi_kind"] = kpi_kind
        if direction:
            built["expected_direction"] = direction
        window = _window_from_args(granularity, pre_count, post_count)
        if window:
            built["window"] = window
        for key in ("other_initiative_starts", "data_source_change_dates"):
            if key in raw:
                built[key] = raw[key]
        return etsah_stats.prepare_windows(built)

    def eval_expr(self, expr: Optional[Expr], env: dict[str, Any]) -> Any:
        if expr is None:
            raise EvalError("empty expression")
        if expr.kind == "lit":
            return expr.value
        if expr.kind == "var":
            if expr.name not in env:
                raise EvalError(f"unknown variable {expr.name}")
            return env[expr.name]
        if expr.kind == "field":
            base = self.eval_expr(expr.base, env)
            if not isinstance(base, dict) or expr.name not in base:
                raise EvalError(f"no field {expr.name}")
            return base[expr.name]
        if expr.kind == "call":
            return self.call(expr.name, [self.eval_expr(arg, env) for arg in expr.args])
        if expr.kind == "unary" and expr.name == "!":
            return not self.eval_expr(expr.left, env)
        if expr.kind == "bin" and expr.name == "&&":
            if not self.eval_expr(expr.left, env):
                return False
            return bool(self.eval_expr(expr.right, env))
        if expr.kind == "bin" and expr.name == "||":
            if self.eval_expr(expr.left, env):
                return True
            return bool(self.eval_expr(expr.right, env))
        if expr.kind == "bin":
            return self._bin(expr.name, self.eval_expr(expr.left, env), self.eval_expr(expr.right, env))
        raise EvalError(f"cannot evaluate {expr.kind}")

    def _bin(self, op: str, left: Any, right: Any) -> Any:
        if op == "&&":
            return bool(left) and bool(right)
        if op == "||":
            return bool(left) or bool(right)
        if op == "!=":
            return not self._bin("==", left, right)
        if op in ("==", "<", "<=", ">", ">="):
            return _cmp(op, left, right)
        if op in ("+", "-", "*", "/"):
            return _arith(op, left, right)
        raise EvalError(f"unknown operator {op}")

    def eval_block(self, stmts: list[Stmt], env: dict[str, Any]) -> Any:
        for stmt in stmts:
            if stmt.kind == "let":
                env[stmt.name] = self.eval_expr(stmt.expr, env)
            elif stmt.kind == "return":
                return self.eval_expr(stmt.expr, env)
            elif stmt.kind == "if":
                if self.eval_expr(stmt.expr, env):
                    if _returns(stmt.body):
                        return self.eval_block(stmt.body, dict(env))
                    self.eval_block(stmt.body, env)
                elif stmt.orelse:
                    if _returns(stmt.orelse):
                        return self.eval_block(stmt.orelse, dict(env))
                    self.eval_block(stmt.orelse, env)
            else:
                raise EvalError(f"unknown statement {stmt.kind}")
        raise EvalError("flow did not return")


def _returns(stmts: list[Stmt]) -> bool:
    for stmt in stmts:
        if stmt.kind == "return":
            return True
        if stmt.kind == "if" and stmt.orelse and _returns(stmt.body) and _returns(stmt.orelse):
            return True
    return False


def _num(value: Any) -> Decimal | int:
    if isinstance(value, date):
        return value.toordinal()
    if isinstance(value, bool):
        raise EvalError("bool is not a number")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return _dec(value)


def _cmp(op: str, left: Any, right: Any) -> bool:
    if isinstance(left, str) and isinstance(right, str):
        return {"==": left == right, "<": left < right, ">": left > right, "<=": left <= right, ">=": left >= right}[op]
    if isinstance(left, bool) or isinstance(right, bool):
        if op == "==":
            return bool(left) == bool(right)
        raise EvalError("bool is not ordered")
    if isinstance(left, date) and isinstance(right, date):
        left_n: Any = left.toordinal()
        right_n: Any = right.toordinal()
    else:
        left_n = _num(left)
        right_n = _num(right)
        if isinstance(left_n, int) and isinstance(right_n, Decimal):
            left_n = Decimal(left_n)
        if isinstance(right_n, int) and isinstance(left_n, Decimal):
            right_n = Decimal(right_n)
    return {">": left_n > right_n, "<": left_n < right_n, ">=": left_n >= right_n, "<=": left_n <= right_n, "==": left_n == right_n}[op]


def _arith(op: str, left: Any, right: Any) -> Any:
    if op == "-" and isinstance(left, date) and isinstance(right, int) and not isinstance(right, bool):
        from datetime import timedelta

        return left - timedelta(days=right)
    if op == "+" and isinstance(left, date) and isinstance(right, int):
        from datetime import timedelta

        return left + timedelta(days=right)
    if op == "+" and isinstance(left, int) and isinstance(right, date):
        from datetime import timedelta

        return right + timedelta(days=left)
    if op == "-" and isinstance(left, date) and isinstance(right, date):
        return (left - right).days
    use_decimal = isinstance(left, Decimal) or isinstance(right, Decimal)
    if use_decimal:
        a, b = _dec(left), _dec(right)
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0:
            raise EvalError("division by zero")
        return a / b
    a_i, b_i = int(left), int(right)
    if op == "+":
        return a_i + b_i
    if op == "-":
        return a_i - b_i
    if op == "*":
        return a_i * b_i
    if b_i == 0:
        raise EvalError("division by zero")
    return a_i // b_i


def _bind_inputs(payload: dict[str, Any]) -> dict[str, Any]:
    """Arguments for ``intervention_effect``. Invalid payloads still bind.

    Omitted window bounds are ``-1``. ``prepare_windows`` cuts from these
    arguments. An unreadable start date on the original input is still an error.
    """
    series = payload.get("series")
    if not isinstance(series, list):
        series = _MISSING_SERIES
    start = date(1970, 1, 1)
    parsed = payload.get("start_date")
    if isinstance(parsed, str):
        try:
            start = date.fromisoformat(parsed)
        except ValueError:
            start = date(1970, 1, 1)
    window = payload.get("window") if isinstance(payload.get("window"), dict) else {}
    granularity = payload.get("granularity", "day")
    if not isinstance(granularity, str):
        granularity = "day"
    if granularity == "month":
        pre_count = window.get("pre_months", -1) if isinstance(window, dict) else -1
        post_count = window.get("post_months", -1) if isinstance(window, dict) else -1
    else:
        pre_count = window.get("pre_days", -1) if isinstance(window, dict) else -1
        post_count = window.get("post_days", -1) if isinstance(window, dict) else -1
    if isinstance(pre_count, bool) or not isinstance(pre_count, int):
        pre_count = -1
    if isinstance(post_count, bool) or not isinstance(post_count, int):
        post_count = -1
    kpi_kind = payload.get("kpi_kind") or ""
    direction = payload.get("expected_direction") or ""
    if not isinstance(kpi_kind, str):
        kpi_kind = ""
    if not isinstance(direction, str):
        direction = ""
    return {
        "series": series,
        "start_date": start,
        "pre_count": pre_count,
        "post_count": post_count,
        "granularity": granularity,
        "kpi_kind": kpi_kind,
        "expected_direction": direction,
    }


_EXAMPLE_NAME = "intervention_effect.etsah"
_PAYLOAD_KEYS = {
    "series",
    "start_date",
    "window",
    "granularity",
    "other_initiative_starts",
    "data_source_change_dates",
    "kpi_kind",
    "expected_direction",
}


def intervention_example_path() -> Path:
    """Path of the canonical intervention flow.

    A checkout keeps the file at ``examples/intervention_effect.etsah``.
    An install ships the same file under ``share/etsah/examples/``.
    """
    local = Path(__file__).resolve().parent / "examples" / _EXAMPLE_NAME
    if local.is_file():
        return local
    candidates = [Path(sys.prefix) / "share" / "etsah" / "examples" / _EXAMPLE_NAME]
    candidates.append(Path(__file__).resolve().parent / "share" / "etsah" / "examples" / _EXAMPLE_NAME)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"{_EXAMPLE_NAME} is not installed")


def load_intervention_program() -> Program:
    return Parser(intervention_example_path().read_text(encoding="utf-8")).parse()


def _date_text(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    return value


def _raw_window_error(raw: dict[str, Any], granularity: Any) -> Optional[str]:
    """Reject a JSON window that is not a map of non-negative integers.

    ``1.0`` and ``1e1`` are floats, so they are ``bad_window``. An invalid
    granularity is left for ``prepare_windows`` to report.
    """
    if "window" not in raw:
        return None
    window = raw["window"]
    if window is None or not isinstance(window, dict):
        return "bad_window"
    mode = granularity if isinstance(granularity, str) and granularity else "day"
    if mode not in ("day", "month"):
        return None
    keys = {"pre_months", "post_months"} if mode == "month" else {"pre_days", "post_days"}
    if any(key not in keys for key in window):
        return "bad_window"
    try:
        for value in window.values():
            etsah_stats._window_bound(value)
    except ValueError as exc:
        return str(exc)
    return None


def _window_from_args(granularity: Any, pre_count: Any, post_count: Any) -> dict[str, Any]:
    if granularity == "month":
        pre_key, post_key = "pre_months", "post_months"
    else:
        pre_key, post_key = "pre_days", "post_days"
    window: dict[str, Any] = {}
    for key, count in ((pre_key, pre_count), (post_key, post_count)):
        if isinstance(count, int) and not isinstance(count, bool) and count == -1:
            continue
        if count is None:
            continue
        window[key] = count
    return window


def run_intervention(program: Program, payload: dict[str, Any]) -> dict[str, Any]:
    flow = next((item for item in program.flows if item.name == "intervention_effect"), None)
    if flow is None:
        raise EvalError("flow intervention_effect is missing")
    interp = Interpreter(program, payload)
    raw = interp.eval_block(flow.body, _bind_inputs(payload))
    if not isinstance(raw, dict):
        raise EvalError("flow did not return a record")
    return _public_report(raw)
