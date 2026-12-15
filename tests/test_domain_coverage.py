"""Every registered pattern is classified in the finance/legal coverage map."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import support  # noqa: F401
from etsahc import (
    DEFAULT_REGISTRY,
    analyze_security,
    load_registry,
    parse_app,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "domain-coverage.md"
EXAMPLES = ROOT / "patterns" / "examples"


def _classification_rows(text: str) -> list[tuple[str, str]]:
    """Pattern cell and status cell from tables that classify patterns.

    The cross-cutting control table mentions pattern names, but it has no
    status column, so a mention there does not classify the pattern.
    """
    lines = text.splitlines()
    rows: list[tuple[str, str]] = []
    index = 0
    while index < len(lines):
        header = lines[index].strip()
        if not header.startswith("|") or "状態" not in header:
            index += 1
            continue
        cells = [cell.strip() for cell in header.strip("|").split("|")]
        pattern_header = "パターン" if "パターン" in cells else "既存パターン"
        if pattern_header not in cells or "状態" not in cells:
            index += 1
            continue
        pattern_idx = cells.index(pattern_header)
        status_idx = cells.index("状態")
        index += 1
        if index < len(lines) and re.fullmatch(r"\|[\s|:-]+\|", lines[index].strip()):
            index += 1
        while index < len(lines) and lines[index].strip().startswith("|"):
            body = [cell.strip() for cell in lines[index].strip().strip("|").split("|")]
            if len(body) > max(pattern_idx, status_idx):
                rows.append((body[pattern_idx], body[status_idx]))
            index += 1
    return rows


def _pattern_names(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


class TestDomainCoverage(unittest.TestCase):
    def test_every_registry_pattern_has_a_table_row(self) -> None:
        rows = _classification_rows(DOC.read_text(encoding="utf-8"))
        classified = {name for cell, _status in rows for name in _pattern_names(cell)}
        registry = load_registry(DEFAULT_REGISTRY)
        missing = [name for name in sorted(registry) if name not in classified]
        self.assertEqual(missing, [], f"patterns missing a table row in {DOC.name}: {missing}")

    def test_done_mark_has_a_labeled_policy_example(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        missing: list[str] = []
        for pattern_cell, status in _classification_rows(DOC.read_text(encoding="utf-8")):
            if status != "済":
                continue
            names = [name for name in _pattern_names(pattern_cell) if name in registry]
            if not names:
                missing.append(pattern_cell)
                continue
            for name in names:
                example = EXAMPLES / f"{name}_policy.etsah"
                if not example.is_file():
                    missing.append(name)
                    continue
                app = parse_app(example.read_text(encoding="utf-8"))
                if not any(use.name == name for use in app.patterns):
                    missing.append(f"{name} example does not apply {name}")
                    continue
                declared = {
                    label
                    for entity in app.entities
                    for labels in entity.field_labels.values()
                    for label in labels
                }
                if not declared & {"pii", "internal", "secret"}:
                    missing.append(f"{name} example declares no label")
                    continue
                errors = [d for d in validate(app, registry) if d.severity == "error"]
                if errors:
                    missing.append(f"{name}: {errors[0].message}")
                    continue
                security = analyze_security(app, registry)
                verified = not any(item.severity == "error" for item in security.problems)
                complete = bool(security.checked and verified and not security.unresolved)
                if not complete or not security.guarantees:
                    missing.append(f"{name} security report is not complete")
        self.assertEqual(missing, [])

    def test_finance_and_legal_sections_exist(self) -> None:
        text = DOC.read_text(encoding="utf-8")
        self.assertIn("## 財務", text)
        self.assertIn("## 法務・コンプライアンス", text)
        self.assertIn("## 完了条件", text)
        self.assertIn("法的助言ではない", text)


if __name__ == "__main__":
    unittest.main()
