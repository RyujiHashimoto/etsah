"""Japanese business-rule templates for fictional small companies.

Each sample under examples/ja/ states a common decision: a quote discount
limit, keeping personal information inside the company, expense approval,
the contract approver, and a rental return deadline. Companies, roles,
amounts, dates, and numbers are invented.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

import support  # noqa: F401
from etsah import Checker, Parser

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "examples" / "ja"
NAMES = (
    "quote_discount_limit.etsah",
    "personal_info_internal_only.etsah",
    "expense_approval.etsah",
    "contract_approver.etsah",
    "rental_return_deadline.etsah",
)


def _child_env() -> dict[str, str]:
    """Force UTF-8 in the child so a non-UTF-8 locale cannot change the check output."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def _run_check(name: str) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "etsah.py", "check", f"examples/ja/{name}"],
        cwd=ROOT,
        env=_child_env(),
        capture_output=True,
    )
    stdout = proc.stdout.decode("utf-8")
    stderr = proc.stderr.decode("utf-8")
    return proc.returncode, stdout, stderr


def _diagnostics(name: str) -> list:
    text = (SAMPLES / name).read_text(encoding="utf-8")
    return list(Checker(Parser(text).parse()).check())


class JapaneseBusinessRuleTests(unittest.TestCase):
    def test_each_sample_passes_etsah_check(self) -> None:
        for name in NAMES:
            with self.subTest(name=name):
                code, stdout, stderr = _run_check(name)
                self.assertEqual(code, 0, stdout + stderr)

    def test_samples_have_no_errors_or_warnings(self) -> None:
        for name in NAMES:
            self.assertEqual(_diagnostics(name), [], name)

    def test_each_sample_has_a_japanese_explanation_header(self) -> None:
        for name in NAMES:
            first = (SAMPLES / name).read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(first.startswith("# "), name)
            self.assertRegex(first, "[ぁ-んァ-ン一-龥]", name)
        readme = (SAMPLES / "README.md").read_text(encoding="utf-8")
        for name in NAMES:
            self.assertIn(name, readme)
        self.assertIn("静的な検査", readme)
        self.assertIn("impl native", readme)
        self.assertIn("W-PRE", readme)
        self.assertIn("終了コードは 0 のまま", readme)

    def test_samples_are_fictional_and_have_no_contact_details(self) -> None:
        for name in NAMES:
            text = (SAMPLES / name).read_text(encoding="utf-8")
            self.assertIn("架空", text, name)
            self.assertNotIn("@example", text, name)

    def test_rules_reject_a_broken_case(self) -> None:
        quote = (SAMPLES / "quote_discount_limit.etsah").read_text(encoding="utf-8")
        over = quote.replace("8000.00, 10", "15000.00, 10")
        self.assertNotEqual(over, quote)
        codes = [item.code for item in Checker(Parser(over).parse()).check() if item.severity == "error"]
        self.assertEqual(codes, ["E-PRE"])

        rental = (SAMPLES / "rental_return_deadline.etsah").read_text(encoding="utf-8")
        late = rental.replace("2026-12-18)", "2026-12-25)")
        self.assertNotEqual(late, rental)
        codes = [item.code for item in Checker(Parser(late).parse()).check() if item.severity == "error"]
        self.assertEqual(codes, ["E-PRE"])
