"""The 73 core-system initiative-effect cases, checked against the oracle and the Etsah flow.

The cases come from the core system's tests/fixtures/initiative-effect-cases.json.
Every input is a fictional series of dates and numbers.
"""
from __future__ import annotations

import json
import math
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import support  # noqa: F401
from etsah import Parser
import etsah_stats
from etsah_eval import Interpreter, _bind_inputs, run_intervention
from support import ROOT

CASES = ROOT / "tests" / "fixtures" / "initiative-effect-cases.json"
EXAMPLE = ROOT / "examples" / "intervention_effect.etsah"
TOL = Decimal("1e-9")


def _restore_nonfinite(value):
    """The fixture writes NaN and Infinity as {"$nonfinite": "NaN"}; turn them back into floats."""
    if isinstance(value, list):
        return [_restore_nonfinite(item) for item in value]
    if isinstance(value, dict):
        if isinstance(value.get("$nonfinite"), str):
            return float(value["$nonfinite"])
        return {key: _restore_nonfinite(item) for key, item in value.items()}
    return value


def _payload(text: str) -> dict:
    # Keep JSON fractions as Decimal so the written digits are not rounded by float.
    return _restore_nonfinite(json.loads(text, parse_float=Decimal))


def _expected(value):
    """The fixture stores decimals as {"$d": "..."}; read them as Decimal."""
    if isinstance(value, dict):
        if set(value) == {"$d"}:
            return Decimal(value["$d"])
        return {key: _expected(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_expected(item) for item in value]
    return value


def _gaps(actual, expected, path: str, out: list[str]) -> None:
    """Collect mismatches. Numbers match within 1e-9 absolute or relative."""
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or set(actual) != set(expected):
            out.append(f"{path}: keys {sorted(actual) if isinstance(actual, dict) else actual!r} != {sorted(expected)}")
            return
        for key in expected:
            _gaps(actual[key], expected[key], f"{path}.{key}", out)
        return
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            out.append(f"{path}: {actual!r} != {expected!r}")
            return
        for index, (left, right) in enumerate(zip(actual, expected)):
            _gaps(left, right, f"{path}[{index}]", out)
        return
    if isinstance(expected, Decimal):
        if isinstance(actual, bool) or not isinstance(actual, (Decimal, int, float)):
            out.append(f"{path}: {actual!r} is not a number, expected {expected}")
            return
        if isinstance(actual, float) and not math.isfinite(actual):
            out.append(f"{path}: nonfinite {actual!r} != {expected}")
            return
        if isinstance(actual, Decimal) and not actual.is_finite():
            out.append(f"{path}: nonfinite {actual!r} != {expected}")
            return
        if not expected.is_finite():
            out.append(f"{path}: {actual!r} != nonfinite {expected!r}")
            return
        left = actual if isinstance(actual, Decimal) else Decimal(str(actual))
        if not left.is_finite():
            out.append(f"{path}: nonfinite {left!r} != {expected}")
            return
        gap = abs(left - expected)
        scale = max(abs(left), abs(expected), Decimal(1))
        if gap > TOL and gap > TOL * scale:
            out.append(f"{path}: {left} != {expected}")
        return
    if type(actual) is not type(expected) or actual != expected:
        out.append(f"{path}: {actual!r} != {expected!r}")


class TestInitiativeEffectCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.fixture = json.loads(CASES.read_text(encoding="utf-8"))
        cls.program = Parser(EXAMPLE.read_text(encoding="utf-8")).parse()

    def test_fixture_has_73_cases(self) -> None:
        cases = self.fixture["cases"]
        self.assertEqual(len(cases), 73)
        self.assertEqual(len({case["name"] for case in cases}), 73)

    def test_python_oracle_matches_every_case(self) -> None:
        for case in self.fixture["cases"]:
            with self.subTest(case=case["name"]):
                out: list[str] = []
                _gaps(etsah_stats.intervention_effect(_payload(case["input_text"])), _expected(case["expected"]), "", out)
                self.assertEqual(out, [])

    def test_etsah_flow_matches_every_case(self) -> None:
        for case in self.fixture["cases"]:
            with self.subTest(case=case["name"]):
                out: list[str] = []
                result = run_intervention(self.program, _payload(case["input_text"]))
                _gaps(result, _expected(case["expected"]), "", out)
                self.assertEqual(out, [])

    def test_negative_baseline_rates_use_the_absolute_value(self) -> None:
        # AI CEO decision: the change rate is (B - A) / |A|, not (B - A) / A.
        checked = 0
        wrong_sign = 0
        for case in self.fixture["cases"]:
            expected = _expected(case["expected"])
            base = expected["pre"]["mean"]
            rate = expected["change_rate_pct"]
            if base is None or base >= 0 or rate is None:
                continue
            checked += 1
            with self.subTest(case=case["name"]):
                want = expected["diff"] / abs(base) * 100
                self.assertLessEqual(abs(rate - want), TOL * max(abs(want), Decimal(1)))
                if expected["diff"] != 0:
                    wrong_sign += 1
                    self.assertGreater(rate * expected["diff"], 0)
        self.assertGreaterEqual(checked, 1)
        self.assertGreaterEqual(wrong_sign, 1)

    def test_nonfinite_results_are_mismatches(self) -> None:
        finite = Decimal("1.5")
        samples = (
            Decimal("Infinity"),
            Decimal("-Infinity"),
            Decimal("NaN"),
            float("inf"),
            float("-inf"),
            float("nan"),
        )
        for actual in samples:
            out: list[str] = []
            _gaps(actual, finite, "value", out)
            self.assertEqual(len(out), 1, actual)
            self.assertIn("nonfinite", out[0])

    def test_replacement_series_is_used_when_the_payload_series_is_malformed(self) -> None:
        payload = {
            "series": "not-a-list",
            "start_date": "2026-05-05",
            "window": {"pre_days": 1, "post_days": 1},
        }
        interp = Interpreter(self.program, payload)
        replacement = [
            {"date": "2026-05-04", "value": 10},
            {"date": "2026-05-05", "value": 30},
        ]
        cut = interp._prepare([replacement, date(2026, 5, 5), 1, 1, "day", "", ""])
        self.assertEqual(cut["error"], "")
        self.assertEqual(cut["pre"], [Decimal(10)])
        self.assertEqual(cut["post"], [Decimal(30)])

        forwarded = _bind_inputs(payload)["series"]
        self.assertNotIsInstance(forwarded, list)
        bad = interp._prepare([forwarded, date(2026, 5, 5), 1, 1, "day", "", ""])
        self.assertEqual(bad["error"], "bad_series")
        self.assertEqual(run_intervention(self.program, payload)["error"], "bad_series")


if __name__ == "__main__":
    unittest.main()
