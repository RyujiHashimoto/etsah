"""Exercise the minimal English contract using the public CLI."""
from __future__ import annotations

import subprocess
import sys
import unittest

from support import ROOT


class TestHelloExample(unittest.TestCase):
    def test_hello_contract_checks_cleanly(self) -> None:
        result = subprocess.run(
            [sys.executable, "etsah.py", "check", "examples/hello.etsah"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 error(s), 0 warning(s)", result.stdout)
