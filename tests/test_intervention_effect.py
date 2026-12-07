"""The intervention-effect flow agrees with the Python oracle."""
from __future__ import annotations

import unittest
from decimal import Decimal
from pathlib import Path

import support  # noqa: F401
from etsah import Parser
from etsah_eval import run_intervention
from etsah_stats import intervention_effect, student_t_crit, student_t_p
from support import ROOT, check, codes

EXAMPLE = ROOT / "examples" / "intervention_effect.etsah"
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
        self.assertEqual(result["warnings"], ["small_sample"])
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
            ({**base, "series": [{"date": "2026-01-01", "value": float("nan")}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
            ({**base, "series": [{"date": "2026-01-01", "value": float("inf")}, {"date": "2026-01-02", "value": 2}]}, "bad_number"),
        ]
        for payload, code in cases:
            with self.subTest(code=code):
                result = self._agree(payload)
                self.assertEqual(result["error"], code)
                self.assertIsNone(result["diff"])
                self.assertEqual(result["warnings"], [])

    def test_builtin_call_has_no_effect(self) -> None:
        diags = check(
            """
            flow pure_mean(xs: List<Decimal>) -> Decimal
              let total = mean(xs)
              return total
            """
        )
        self.assertEqual(codes(diags, "error"), [])


if __name__ == "__main__":
    unittest.main()
