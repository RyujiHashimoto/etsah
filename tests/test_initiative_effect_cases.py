"""The 73 core-system initiative-effect cases, checked against the oracle and the Etsah flow.

The cases come from the core system's tests/fixtures/initiative-effect-cases.json.
Every input is a fictional series of dates and numbers.
"""
from __future__ import annotations

import json
import unittest
from decimal import Decimal
from pathlib import Path

import support  # noqa: F401
from etsah import Parser
import etsah_stats
from etsah_eval import run_intervention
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
        left = actual if isinstance(actual, Decimal) else Decimal(str(actual))
        gap = abs(left - expected)
        if gap > TOL and gap > TOL * max(abs(left), abs(expected), Decimal(1)):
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


if __name__ == "__main__":
    unittest.main()
