"""Generate tests/fixtures/student_t_scipy.json.

SciPy is used only here. The unit tests and CI compare the committed JSON
and do not import SciPy.

    python3 -m pip install scipy
    python3 tools/generate_student_t_fixture.py
"""
from __future__ import annotations

import json
from pathlib import Path

import scipy
from scipy.stats import t

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "student_t_scipy.json"
DFS = [1, 2, 3, 5, 10, 30, 100, 1000]
TS = [0, 0.5, 1, 1.96, 2.5, 5, 10]


def main() -> None:
    pairs = []
    for df in DFS:
        crit = float(t.ppf(0.975, df))
        for value in TS:
            pairs.append({
                "df": df,
                "t": value,
                "p": float(t.sf(abs(value), df) * 2),
                "crit_975": crit,
            })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "scipy_version": scipy.__version__,
                "tolerance": "1e-9",
                "note": "Two-sided survival t.sf(|t|, df) * 2, and the 0.975 quantile t.ppf(0.975, df).",
                "pairs": pairs,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {OUT} ({len(pairs)} pairs, scipy {scipy.__version__})")


if __name__ == "__main__":
    main()
