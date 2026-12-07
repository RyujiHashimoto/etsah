"""Evaluate a pure Etsah flow that uses the numeric builtins.

The checker does not run this. ``run_intervention`` evaluates
``intervention_effect`` in ``examples/intervention_effect.etsah``.
``prepare_windows`` is the one list builtin: Etsah has no loop, so the
calendar cut, sort, and null drop live here. Means, the Welch formula,
the change rate, and the small-sample warning are the flow.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

import etsah_stats
from etsah import Expr, Program, Stmt


class EvalError(Exception):
    pass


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


def _public_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Turn the flow's packed record into the oracle's null-able shape."""
    error = raw.get("error") or None
    stats = raw.get("stats") or "none"
    warnings = list(raw.get("warnings") or [])
    if error:
        return etsah_stats._empty(error, 0)
    pre_n = int(raw["pre_n"])
    post_n = int(raw["post_n"])
    excluded = int(raw["excluded"])
    not_computed = raw.get("not_computed") or None
    if stats == "none":
        return etsah_stats._stats(excluded, pre_n, None, None, post_n, None, None, None, None, None, warnings, not_computed)
    pre_mean = _dec(raw["pre_mean"])
    post_mean = _dec(raw["post_mean"])
    diff = _dec(raw["diff"])
    rate = None if raw.get("change_rate_reason") else _dec(raw["change_rate_pct"])
    rate_reason = raw.get("change_rate_reason") or None
    if stats == "means":
        return etsah_stats._stats(
            excluded, pre_n, pre_mean, None, post_n, post_mean, None, diff, rate, rate_reason, warnings, not_computed
        )
    pre_sd = _dec(raw["pre_sd"])
    post_sd = _dec(raw["post_sd"])
    if stats == "zero_variance":
        return etsah_stats._stats(
            excluded, pre_n, pre_mean, pre_sd, post_n, post_mean, post_sd, diff, rate, rate_reason, warnings, not_computed
        )
    return etsah_stats._stats(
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
        _dec(raw["t"]),
        _dec(raw["df"]),
        _dec(raw["p"]),
        _dec(raw["ci_low"]),
        _dec(raw["ci_high"]),
        raw.get("label") or None,
    )


class Interpreter:
    def __init__(self, program: Program, payload: dict[str, Any]):
        self.program = program
        self.payload = payload
        self.ops = {op.name: op for op in program.ops}

    def call(self, name: str, args: list[Any]) -> Any:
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
        if name == "prepare_windows":
            return self._prepare(args)
        op = self.ops.get(name)
        if op is None or not op.native:
            raise EvalError(f"cannot evaluate {name}")
        return {param: value for (param, _typ), value in zip(op.params, args)}

    def _prepare(self, args: list[Any]) -> dict[str, Any]:
        cut = etsah_stats.prepare_windows(self.payload)
        if cut["error"]:
            return cut
        series, start, pre_days, post_days = args
        if not self._forwarded(series, start, pre_days, post_days):
            return etsah_stats._error("wiring")
        return cut

    def _forwarded(self, series: Any, start: Any, pre_days: Any, post_days: Any) -> bool:
        payload = self.payload
        if not isinstance(series, list) or not isinstance(start, date):
            return False
        if not isinstance(pre_days, int) or not isinstance(post_days, int):
            return False
        if start.isoformat() != payload.get("start_date"):
            return False
        window = payload.get("window") or {}
        if not isinstance(window, dict):
            return False
        expect_pre = window["pre_days"] if "pre_days" in window else -1
        expect_post = window["post_days"] if "post_days" in window else -1
        if pre_days != expect_pre or post_days != expect_post:
            return False
        raw = payload.get("series")
        return isinstance(raw, list) and len(raw) == len(series)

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
    if op == "==" and isinstance(left, str) and isinstance(right, str):
        return left == right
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

    Omitted window bounds are ``-1``. ``prepare_windows`` reads the original
    payload for structural errors and checks that the flow forwarded these
    arguments.
    """
    series = payload.get("series")
    if not isinstance(series, list):
        series = []
    start = date(1970, 1, 1)
    parsed = payload.get("start_date")
    if isinstance(parsed, str):
        try:
            start = date.fromisoformat(parsed)
        except ValueError:
            start = date(1970, 1, 1)
    window = payload.get("window") if isinstance(payload.get("window"), dict) else {}
    pre_days = window.get("pre_days", -1) if isinstance(window, dict) else -1
    post_days = window.get("post_days", -1) if isinstance(window, dict) else -1
    if isinstance(pre_days, bool) or not isinstance(pre_days, int):
        pre_days = -1
    if isinstance(post_days, bool) or not isinstance(post_days, int):
        post_days = -1
    return {
        "series": series,
        "start_date": start,
        "pre_days": pre_days,
        "post_days": post_days,
    }


def run_intervention(program: Program, payload: dict[str, Any]) -> dict[str, Any]:
    flow = next((item for item in program.flows if item.name == "intervention_effect"), None)
    if flow is None:
        raise EvalError("flow intervention_effect is missing")
    interp = Interpreter(program, payload)
    raw = interp.eval_block(flow.body, _bind_inputs(payload))
    if not isinstance(raw, dict):
        raise EvalError("flow did not return a record")
    return _public_report(raw)
