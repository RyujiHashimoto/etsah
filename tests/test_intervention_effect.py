"""The intervention-effect flow agrees with the Python oracle."""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import support  # noqa: F401
from etsah import Parser
import etsah_stats
from etsah_eval import EvalError, Interpreter, load_intervention_program, run_intervention
from etsah_stats import intervention_effect, least_squares, sample_variance, student_t_crit, student_t_p
from support import ROOT, check, codes, parse

EXAMPLE = ROOT / "examples" / "intervention_effect.etsah"
T_FIXTURE = ROOT / "tests" / "fixtures" / "student_t_scipy.json"
TOL = Decimal("1e-9")


def _close(actual, expected, path: str = "") -> None:
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        assert set(actual) == set(expected), path
        for key in expected:
            _close(actual[key], expected[key], f"{path}.{key}")
        return
    if isinstance(expected, list):
        assert actual == expected, path
        return
    if expected is None or isinstance(expected, (str, int, bool)):
        assert actual == expected, (path, actual, expected)
        return
    left = actual if isinstance(actual, Decimal) else Decimal(str(actual))
    right = expected if isinstance(expected, Decimal) else Decimal(str(expected))
    gap = abs(left - right)
    scale = max(abs(left), abs(right), Decimal(1))
    assert gap <= TOL or gap <= TOL * scale, (path, left, right, gap)


class TestInterventionEffect(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.program = Parser(EXAMPLE.read_text(encoding="utf-8")).parse()

    def _agree(self, payload: dict) -> dict:
        oracle = intervention_effect(payload)
        etsah = run_intervention(self.program, payload)
        _close(etsah, oracle)
        return oracle

    def test_example_checks(self) -> None:
        diags = check(EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(codes(diags, "error"), [])

    def test_student_t_matches_the_scipy_fixture(self) -> None:
        data = json.loads(T_FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(data["scipy_version"], "1.18.1")
        self.assertGreaterEqual(len(data["pairs"]), 50)
        limit = Decimal(data["tolerance"])
        for pair in data["pairs"]:
            got_p = student_t_p(pair["t"], pair["df"])
            got_c = student_t_crit(pair["df"])
            self.assertLessEqual(abs(got_p - Decimal(str(pair["p"]))), limit)
            self.assertLessEqual(abs(got_c - Decimal(str(pair["crit_975"]))), limit)

    def test_student_t_critical_value_is_within_tolerance(self) -> None:
        # Two-sided 5% point for df=10, and the normal limit.
        gap10 = abs(student_t_crit(10) - Decimal("2.228138851986274"))
        self.assertLessEqual(gap10, TOL)
        # df = 1_000_000 is still a finite-df value, so it sits a few millionths
        # above the normal limit 1.959963984540054. The solver itself is tighter.
        gap_wide = abs(student_t_crit(1_000_000) - Decimal("1.959963984540054"))
        self.assertLessEqual(gap_wide, Decimal("1e-5"))
        self.assertEqual(student_t_p(0, 10), Decimal(1))

    def test_monthly_unordered_negative_pre_is_a_small_sample(self) -> None:
        payload = {
            "series": [
                {"date": "2026-03-15", "value": 10},
                {"date": "2026-01-01", "value": 1},
                {"date": "2026-02-01", "value": -2},
                {"date": "2026-03-01", "value": 3},
                {"date": "2026-04-01", "value": 4},
                {"date": "2026-05-01", "value": 8},
            ],
            "start_date": "2026-03-01",
            "window": {"pre_days": 120, "post_days": 90},
        }
        result = self._agree(payload)
        self.assertEqual(result["pre"]["n"], 2)
        self.assertEqual(result["pre"]["mean"], Decimal("-0.5"))
        self.assertEqual(result["warnings"], ["small_sample", "seasonal_window"])
        self.assertEqual(result["label"], "p>=0.05")
        self.assertIsNone(result["error"])

    def test_nulls_inside_the_window_are_excluded(self) -> None:
        payload = {
            "series": [
                {"date": "2026-01-01", "value": 10},
                {"date": "2026-01-10", "value": None},
                {"date": "2026-01-20", "value": 30},
                {"date": "2025-01-01", "value": None},
                {"date": "2026-02-01", "value": 40},
                {"date": "2026-02-10", "value": None},
                {"date": "2026-06-01", "value": 99},
            ],
            "start_date": "2026-02-01",
            "window": {"pre_days": 40, "post_days": 20},
        }
        result = self._agree(payload)
        self.assertEqual(result["excluded"], 2)
        self.assertEqual(result["pre"]["n"], 2)
        self.assertEqual(result["post"]["n"], 1)
        self.assertEqual(result["not_computed"], "insufficient_points")
        self.assertIsNone(result["post"]["sd"])
        self.assertEqual(result["diff"], Decimal(20))
        self.assertIn("small_sample", result["warnings"])

    def test_pre_mean_zero_keeps_the_rate_null(self) -> None:
        payload = {
            "series": [
                {"date": "2026-01-01", "value": -2},
                {"date": "2026-01-02", "value": 2},
                {"date": "2026-01-03", "value": 4},
                {"date": "2026-01-04", "value": 6},
            ],
            "start_date": "2026-01-03",
        }
        result = self._agree(payload)
        self.assertEqual(result["pre"]["mean"], Decimal(0))
        self.assertIsNone(result["change_rate_pct"])
        self.assertEqual(result["change_rate_reason"], "pre_mean_zero")
        self.assertIsNotNone(result["t"])
        self.assertIn("small_sample", result["warnings"])

    def test_one_post_point_skips_the_t_test(self) -> None:
        payload = {
            "series": [
                {"date": "2026-04-01", "value": 2},
                {"date": "2026-04-02", "value": 4},
                {"date": "2026-04-03", "value": 9},
            ],
            "start_date": "2026-04-03",
            "window": {"pre_days": 2, "post_days": 1},
        }
        result = self._agree(payload)
        self.assertEqual(result["post"]["n"], 1)
        self.assertEqual(result["post"]["mean"], Decimal(9))
        self.assertIsNone(result["t"])
        self.assertIsNone(result["p"])
        self.assertIsNone(result["ci_low"])
        self.assertEqual(result["not_computed"], "insufficient_points")
        self.assertEqual(result["label"], None)

    def test_zero_variance_on_both_sides(self) -> None:
        payload = {
            "series": [
                {"date": "2026-05-01", "value": 3},
                {"date": "2026-05-02", "value": 3},
                {"date": "2026-05-03", "value": 3},
                {"date": "2026-05-04", "value": 3},
            ],
            "start_date": "2026-05-03",
        }
        result = self._agree(payload)
        self.assertEqual(result["diff"], Decimal(0))
        self.assertEqual(result["pre"]["sd"], Decimal(0))
        self.assertEqual(result["post"]["sd"], Decimal(0))
        self.assertEqual(result["not_computed"], "zero_variance")
        self.assertIsNone(result["t"])
        self.assertIsNone(result["p"])
        self.assertEqual(result["change_rate_pct"], Decimal(0))

    def test_six_and_six_has_no_small_sample_warning(self) -> None:
        series = []
        for day, value in enumerate(
            [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13], start=1
        ):
            series.append({"date": f"2026-07-{day:02d}", "value": value})
        result = self._agree({"series": series, "start_date": "2026-07-07"})
        self.assertEqual(result["pre"]["n"], 6)
        self.assertEqual(result["post"]["n"], 6)
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["label"], "p<0.05")
        self.assertIsNone(result["not_computed"])

    def test_monthly_decline_is_an_effect_after_the_trend(self) -> None:
        months = [
            "2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01",
            "2026-05-01", "2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01",
        ]
        values = [120, 110, 100, 90, 80, 70, 80, 75, 70]
        result = self._agree({
            "granularity": "month",
            "series": [{"date": day, "value": value} for day, value in zip(months, values)],
            "start_date": "2026-07-01",
            "window": {"pre_months": 6, "post_months": 3},
            "expected_direction": "up",
        })
        self.assertEqual(result["diff"], Decimal(-20))
        self.assertEqual(result["trend_adjusted"]["diff"], Decimal(25))
        self.assertEqual(result["trend_adjusted"]["residual_sd"], Decimal(0))
        self.assertEqual(result["verdict"], "effect")
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["warnings"], ["small_sample", "seasonal_window"])
        self.assertNotIn("cause", " ".join(reason["text"] for reason in result["reasons"]))

    def test_missing_month_overlap_low_count_and_opposite_change(self) -> None:
        months = [
            "2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01",
            "2026-05-01", "2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01",
        ]
        base = [{"date": day, "value": value} for day, value in zip(months, [120, 110, 100, 90, 80, 70, 80, 75, 70])]
        window = {"pre_months": 6, "post_months": 3}
        missing = self._agree({
            "granularity": "month",
            "series": [point for point in base if point["date"] != "2026-03-01"],
            "start_date": "2026-07-01",
            "window": window,
            "expected_direction": "up",
        })
        self.assertEqual(missing["verdict"], "insufficient_data")
        self.assertEqual(missing["missing_months"], ["2026-03-01"])
        self.assertEqual([item["code"] for item in missing["reasons"]], ["missing_month"])

        overlap = self._agree({
            "granularity": "month",
            "series": base,
            "start_date": "2026-07-01",
            "window": window,
            "expected_direction": "up",
            "other_initiative_starts": ["2026-08-01", "2025-01-01"],
            "data_source_change_dates": ["2026-05-15"],
        })
        self.assertEqual(overlap["verdict"], "insufficient_data")
        self.assertEqual(overlap["overlap_dates"], ["2026-08-01"])
        self.assertEqual(overlap["source_change_dates"], ["2026-05-15"])
        self.assertEqual(
            [item["code"] for item in overlap["reasons"]],
            ["other_initiative", "data_source_change"],
        )

        counted = self._agree({
            "granularity": "month",
            "kpi_kind": "count",
            "series": [
                {"date": "2026-05-01", "value": 2},
                {"date": "2026-06-01", "value": 3},
                {"date": "2026-07-01", "value": 4},
                {"date": "2026-08-01", "value": 1},
                {"date": "2026-09-01", "value": 2},
                {"date": "2026-10-01", "value": 1},
            ],
            "start_date": "2026-08-01",
            "window": {"pre_months": 3, "post_months": 3},
        })
        self.assertEqual(counted["verdict"], "insufficient_data")
        self.assertEqual([item["code"] for item in counted["reasons"]], ["low_count"])
        self.assertEqual(counted["warnings"], ["small_sample"])

        opposite = self._agree({
            "granularity": "month",
            "series": [{"date": day, "value": value} for day, value in zip(months, [120, 110, 100, 90, 80, 70, 20, 10, 0])],
            "start_date": "2026-07-01",
            "window": window,
            "expected_direction": "up",
        })
        self.assertEqual(opposite["verdict"], "no_effect")
        self.assertEqual(opposite["trend_adjusted"]["diff"], Decimal(-40))
        self.assertEqual([item["code"] for item in opposite["reasons"]], ["opposite_change"])

        shifted = self._agree({
            "granularity": "month",
            "series": [{"date": "2026-01-15", "value": 1}, {"date": "2026-02-01", "value": 2}],
            "start_date": "2026-02-01",
        })
        self.assertEqual(shifted["error"], "not_month_start")

    def test_input_errors(self) -> None:
        base = {
            "series": [
                {"date": "2026-01-01", "value": 1},
                {"date": "2026-01-02", "value": 2},
            ],
            "start_date": "2026-01-02",
        }
        cases = [
            ({**base, "series": [{"date": "2026-01-01", "value": 1}, {"date": "2026-01-01", "value": 2}]}, "duplicate_date"),
            ({**base, "series": [{"date": "2026-01-01", "value": "1"}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
            ({**base, "series": [{"date": "2026-01-01", "value": True}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
            ({**base, "series": [{"date": "2026-01-01", "value": 1, "note": "x"}, {"date": "2026-01-02", "value": 2}]}, "unknown_field"),
            ({**base, "start_date": "2026-02-31"}, "bad_date"),
            ({**base, "extra": 1}, "unknown_field"),
            ({**base, "window": {"pre_days": -3}}, "bad_window"),
            ({**base, "window": {"pre_days": 1.0}}, "bad_window"),
            ({**base, "window": {"post_days": 1e1}}, "bad_window"),
            ({**base, "series": [{"date": "2026-01-01", "value": float("nan")}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
            ({**base, "series": [{"date": "2026-01-01", "value": float("inf")}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
        ]
        for payload, code in cases:
            with self.subTest(code=code):
                result = self._agree(payload)
                self.assertEqual(result["error"], code)
                self.assertIsNone(result["diff"])
                self.assertEqual(result["warnings"], [])

    def test_identical_pre_x_keeps_the_raw_result(self) -> None:
        payload = {
            "series": [
                {"date": "2026-05-01", "value": 10},
                {"date": "2026-05-02", "value": 12},
                {"date": "2026-05-03", "value": 11},
                {"date": "2026-05-04", "value": 13},
                {"date": "2026-05-05", "value": 30},
                {"date": "2026-05-06", "value": 32},
                {"date": "2026-05-07", "value": 31},
                {"date": "2026-05-08", "value": 33},
            ],
            "start_date": "2026-05-05",
            "window": {"pre_days": 4, "post_days": 4},
        }
        real = etsah_stats.prepare_windows

        def identical_x(body: dict) -> dict:
            cut = real(body)
            if not cut["error"]:
                cut["pre_x"] = [Decimal(0) for _ in cut["pre_x"]]
            return cut

        etsah_stats.prepare_windows = identical_x
        try:
            result = self._agree(payload)
        finally:
            etsah_stats.prepare_windows = real
        self.assertIsNone(result["error"])
        self.assertEqual(result["diff"], Decimal(20))
        self.assertIsNotNone(result["t"])
        self.assertEqual(result["verdict"], "insufficient_data")
        self.assertEqual([item["code"] for item in result["reasons"]], ["trend_unavailable"])
        self.assertEqual(
            result["trend_adjusted"],
            {
                "slope": None,
                "intercept": None,
                "projected_post_mean": None,
                "diff": None,
                "change_rate_pct": None,
                "change_rate_reason": None,
                "residual_sd": None,
            },
        )
        direct = least_squares(
            [Decimal(1), Decimal(1), Decimal(1)],
            [Decimal(2), Decimal(5), Decimal(9)],
            [Decimal(4)],
        )
        self.assertFalse(direct["available"])
        self.assertEqual(direct["slope"], Decimal(0))

    def test_builtin_call_has_no_effect(self) -> None:
        diags = check(
            """
            flow pure_mean(xs: List<Decimal>) -> Decimal
              let total = mean(xs)
              return total
            """
        )
        self.assertEqual(codes(diags, "error"), [])


class TestQodoFixes(unittest.TestCase):
    def _eval(self, text: str, env: dict | None = None):
        program = parse(text)
        interp = Interpreter(program, {})
        return interp.eval_block(program.flows[0].body, env or {})

    def test_point_and_window_must_match_the_builtin(self) -> None:
        missing = check(
            """
            flow f(xs: List<Decimal>, ys: List<Decimal>, zs: List<Decimal>) -> Decimal
              let fit = least_squares(xs, ys, zs)
              return fit.slope
            """
        )
        self.assertTrue(any("TrendFit" in d.message for d in missing if d.code == "E-TYPE"))

        extra = check(
            """
            type Point {
              date: Date
              value: Decimal
            }
            type WindowCut {
              error: String
              excluded: Int
              pre: List<Decimal>
              post: List<Decimal>
              pre_x: List<Decimal>
              post_x: List<Decimal>
              missing: Bool
              overlap: Bool
              source_change: Bool
              seasonal: Bool
              missing_months: List<String>
              overlap_dates: List<String>
              source_change_dates: List<String>
              note: String
            }
            flow f(series: List<Point>) -> Int
              let cut = prepare_windows(series, 2026-01-02, 1, 1, "day", "", "")
              return cut.excluded
            """
        )
        self.assertTrue(any("WindowCut.note" in d.message for d in extra if d.code == "E-TYPE"))

    def test_least_squares_builtin_reports_identical_x(self) -> None:
        fit = Interpreter(Parser(EXAMPLE.read_text(encoding="utf-8")).parse(), {}).call(
            "least_squares",
            [[Decimal(3), Decimal(3)], [Decimal(1), Decimal(4)], [Decimal(5)]],
        )
        self.assertFalse(fit["available"])
        self.assertEqual(fit["has_sd"], False)

    def test_user_operation_shadows_a_builtin(self) -> None:
        diags = check(
            """
            op abs(x: Decimal) -> Decimal
              impl 0.0
            flow f(x: Decimal) -> Decimal
              return abs(x)
            """
        )
        self.assertEqual(codes(diags, "error"), [])
        result = self._eval(
            """
            op abs(x: Decimal) -> Decimal
              impl 0.0
            flow f(x: Decimal) -> Decimal
              return abs(x)
            """,
            {"x": Decimal("1.5")},
        )
        self.assertEqual(result, Decimal("0.0"))

    def test_native_operation_is_not_an_argument_dict(self) -> None:
        program = parse(
            """
            op abs() -> Int
              impl native
            flow f() -> Int
              return abs()
            """
        )
        self.assertEqual(codes(check(
            """
            op abs() -> Int
              impl native
            flow f() -> Int
              return abs()
            """
        ), "error"), [])
        with self.assertRaises(EvalError) as caught:
            Interpreter(program, {}).call("abs", [])
        self.assertIn("cannot evaluate native operation abs", str(caught.exception))
        self.assertNotIsInstance(caught.exception, IndexError)

    def test_and_or_do_not_evaluate_a_decided_side(self) -> None:
        self.assertIs(
            self._eval(
                """
                flow f() -> Bool
                  return false && (1 / 0 == 1)
                """
            ),
            False,
        )
        self.assertIs(
            self._eval(
                """
                flow f() -> Bool
                  return true || (1 / 0 == 1)
                """
            ),
            True,
        )
        with self.assertRaises(EvalError):
            self._eval(
                """
                flow f() -> Bool
                  return false || (1 / 0 == 1)
                """
            )

    def test_bool_equality_and_string_order(self) -> None:
        self.assertIs(
            self._eval(
                """
                flow f() -> Bool
                  return true == false
                """
            ),
            False,
        )
        self.assertIs(
            self._eval(
                """
                flow f() -> Bool
                  return "a" < "b"
                """
            ),
            True,
        )

    def test_prepare_windows_uses_the_flow_arguments(self) -> None:
        payload = {
            "series": [
                {"date": "2026-01-01", "value": 1},
                {"date": "2026-01-02", "value": 2},
            ],
            "start_date": "2026-01-02",
            "window": {"pre_days": 1, "post_days": 1},
        }
        program = Parser(EXAMPLE.read_text(encoding="utf-8")).parse()
        cut = Interpreter(program, payload)._prepare([
            [
                {"date": "2026-01-01", "value": 10},
                {"date": "2026-01-02", "value": 40},
            ],
            date(2026, 1, 2),
            1,
            1,
            "day",
            "",
            "",
        ])
        self.assertEqual(cut["error"], "")
        self.assertEqual(cut["pre"], [Decimal(10)])
        self.assertEqual(cut["post"], [Decimal(40)])

    def test_identical_large_decimals_have_zero_variance(self) -> None:
        huge = Decimal("1e30") + 1
        self.assertEqual(sample_variance([huge, huge, huge]), Decimal(0))

    def test_huge_t_does_not_underflow_to_zero(self) -> None:
        p = student_t_p(Decimal("1e155"), Decimal(1))
        self.assertGreater(p, 0)
        expect = Decimal(2) / (Decimal(str(math.pi)) * Decimal("1e155"))
        self.assertLess(abs(p - expect) / expect, Decimal("0.01"))

    def test_student_t_crit_brackets_a_small_df(self) -> None:
        crit = student_t_crit(Decimal("0.1"))
        p = student_t_p(crit, Decimal("0.1"))
        self.assertLess(abs(p - Decimal("0.05")), Decimal("1e-6"))

    def test_loader_reads_the_checkout_example(self) -> None:
        program = load_intervention_program()
        self.assertTrue(any(flow.name == "intervention_effect" for flow in program.flows))

    def test_installed_package_ships_the_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.check_call(
                [sys.executable, "-m", "pip", "install", "--target", tmp, str(ROOT), "--quiet"],
                stdout=subprocess.DEVNULL,
            )
            installed = Path(tmp) / "share" / "etsah" / "examples" / "intervention_effect.etsah"
            self.assertTrue(installed.is_file(), f"missing {installed}")
            probe = (
                "import etsah_eval, json\n"
                "program = etsah_eval.load_intervention_program()\n"
                "print(any(flow.name == 'intervention_effect' for flow in program.flows))\n"
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = tmp
            # The checkout's etsah_eval.py is not on this path. Hide the source tree.
            env.pop("PYTHONSAFEPATH", None)
            completed = subprocess.run(
                [sys.executable, "-c", probe],
                cwd=tmp,
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.stdout.strip(), "True")

    def test_builtin_name_is_not_a_declassify_scope_or_approval_hook(self) -> None:
        scope = check(
            """
            label secret
            policy
              declassify secret in mean require role analyst
            """
        )
        self.assertTrue(any("mean" in d.message and d.code == "E-POLICY" for d in scope))
        declared = check(
            """
            label secret
            op sum(x: Int) -> Int
              impl native
            policy
              declassify secret in sum require role analyst
            """
        )
        self.assertFalse(any("not a declared op or flow" in d.message for d in declared))
        hook = check(
            """
            type Id
            op tickets.read(id: Id) -> Id
              eff read(tickets)
              impl native
            agent desk
              doc "Reads tickets"
              allow read(tickets)
              budget run 0 period 0
              limit net 0 hour
              limit emit 0 hour
              audit ast_hash
            gate approve_read
              doc "A lead approves the read"
              approver lead
              before read(tickets)
              on_approved mean
            """
        )
        self.assertTrue(any("mean" in d.message and d.code == "E-UNDEF" for d in hook))
        named = check(
            """
            type Id
            op mean(id: Id) -> Id
              eff read(tickets)
              impl native
            agent desk
              doc "Reads tickets"
              allow read(tickets)
              budget run 0 period 0
              limit net 0 hour
              limit emit 0 hour
              audit ast_hash
            gate approve_read
              doc "A lead approves the read"
              approver lead
              before read(tickets)
              on_approved mean
            """
        )
        self.assertFalse(any(d.code == "E-UNDEF" and "mean" in d.message for d in named))


if __name__ == "__main__":
    unittest.main()
