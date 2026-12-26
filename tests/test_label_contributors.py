"""Contributor labels: desired labels, diffs, and GitHub writes."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import label_contributors as labels


class FakeClient:
    def __init__(
        self,
        current: dict[int, set[str]] | None = None,
        existing: set[str] | None = None,
    ) -> None:
        self.current = {number: set(names) for number, names in (current or {}).items()}
        self.existing = set(existing or ())
        self.calls: list[tuple] = []

    def ensure_label(self, name: str, color: str, description: str) -> bool:
        self.calls.append(("ensure_label", name, color, description))
        if name in self.existing:
            return False
        self.existing.add(name)
        return True

    def labels(self, number: int) -> set[str]:
        self.calls.append(("labels", number))
        return set(self.current.get(number, set()))

    def add_labels(self, number: int, names: set[str]) -> None:
        self.calls.append(("add_labels", number, tuple(sorted(names))))
        self.current.setdefault(number, set()).update(names)

    def remove_label(self, number: int, name: str) -> None:
        self.calls.append(("remove_label", number, name))
        self.current.setdefault(number, set()).discard(name)


def _pull(
    number: int,
    group: str,
    *,
    ai: list[str] | None = None,
    status: str = "open",
) -> dict:
    return {
        "number": number,
        "group": group,
        "status": status,
        "ai_disclosure": ai or [],
    }


class TestDesiredLabels(unittest.TestCase):
    def test_internal_without_ai(self) -> None:
        self.assertEqual(labels.desired_labels(_pull(1, "internal")), {"internal"})

    def test_external_with_ai(self) -> None:
        self.assertEqual(
            labels.desired_labels(_pull(2, "external", ai=["ChatGPT"])),
            {"external", "ai-assisted"},
        )

    def test_missing_ai_disclosure_is_empty(self) -> None:
        self.assertEqual(
            labels.desired_labels({"number": 3, "group": "internal"}),
            {"internal"},
        )

    def test_unknown_group_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            labels.desired_labels(_pull(4, "unknown"))

    def test_non_list_ai_disclosure_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            labels.desired_labels(
                {"number": 5, "group": "external", "ai_disclosure": "ChatGPT"}
            )


class TestPlanChanges(unittest.TestCase):
    def test_adds_group_and_ai_label(self) -> None:
        add, remove = labels.plan_changes({"bug"}, {"external", "ai-assisted"})
        self.assertEqual(add, {"external", "ai-assisted"})
        self.assertEqual(remove, set())

    def test_removes_opposite_and_stale_ai_label(self) -> None:
        add, remove = labels.plan_changes(
            {"internal", "ai-assisted", "bug"}, {"external"}
        )
        self.assertEqual(add, {"external"})
        self.assertEqual(remove, {"internal", "ai-assisted"})

    def test_keeps_unmanaged_labels(self) -> None:
        add, remove = labels.plan_changes({"internal", "documentation"}, {"internal"})
        self.assertEqual(add, set())
        self.assertEqual(remove, set())

    def test_unchanged_when_labels_match(self) -> None:
        add, remove = labels.plan_changes(
            {"external", "ai-assisted"}, {"external", "ai-assisted"}
        )
        self.assertEqual(add, set())
        self.assertEqual(remove, set())

    def test_existing_label_with_different_case_is_unchanged(self) -> None:
        add, remove = labels.plan_changes(
            {"Internal", "AI-Assisted", "bug"}, {"internal"}
        )
        self.assertEqual(add, set())
        self.assertEqual(remove, {"AI-Assisted"})

    def test_removes_case_variant_of_opposite_group(self) -> None:
        add, remove = labels.plan_changes({"Internal"}, {"external", "ai-assisted"})
        self.assertEqual(add, {"external", "ai-assisted"})
        self.assertEqual(remove, {"Internal"})


class TestSelectPulls(unittest.TestCase):
    def test_all_keeps_every_pull(self) -> None:
        pulls = [_pull(1, "internal"), _pull(2, "external", status="merged")]
        self.assertEqual(len(labels.select_pulls(pulls, "all")), 2)

    def test_open_keeps_only_open_pulls(self) -> None:
        pulls = [
            _pull(1, "internal", status="open"),
            _pull(2, "external", status="merged"),
            _pull(3, "external", status="closed"),
        ]
        selected = labels.select_pulls(pulls, "open")
        self.assertEqual([pull["number"] for pull in selected], [1])

    def test_unknown_scope_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            labels.select_pulls([], "merged")


class TestApplyLabels(unittest.TestCase):
    def _apply(self, client: FakeClient, pulls: list[dict], dry_run: bool = False):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            summary = labels.apply_labels(client, pulls, dry_run=dry_run)
        return summary, output.getvalue()

    def test_adds_and_removes_labels(self) -> None:
        client = FakeClient({1: {"internal", "bug"}})
        summary, output = self._apply(
            client, [_pull(1, "external", ai=["ChatGPT"])]
        )
        self.assertEqual(summary.scanned, 1)
        self.assertEqual(summary.changed, 1)
        self.assertEqual(summary.added, 2)
        self.assertEqual(summary.removed, 1)
        self.assertEqual(summary.unchanged, 0)
        self.assertEqual(
            client.current[1], {"external", "ai-assisted", "bug"}
        )
        self.assertIn("#1: add ai-assisted, external; remove internal", output)

    def test_dry_run_makes_no_writes(self) -> None:
        client = FakeClient({1: {"internal"}})
        summary, output = self._apply(
            client, [_pull(1, "external")], dry_run=True
        )
        self.assertEqual(summary.changed, 1)
        self.assertEqual(summary.added, 1)
        self.assertEqual(summary.removed, 1)
        self.assertEqual(client.current[1], {"internal"})
        self.assertEqual(
            [call[0] for call in client.calls], ["labels"]
        )
        self.assertIn("[dry-run] #1:", output)

    def test_unchanged_pull_has_no_writes(self) -> None:
        client = FakeClient({1: {"internal"}})
        summary, _ = self._apply(client, [_pull(1, "internal")])
        self.assertEqual(summary.unchanged, 1)
        self.assertEqual(summary.changed, 0)
        self.assertEqual([call[0] for call in client.calls], ["labels"])

    def test_invalid_number_is_rejected_before_read(self) -> None:
        client = FakeClient()
        with self.assertRaises(ValueError):
            labels.apply_labels(
                client, [{"number": "1", "group": "internal"}]
            )
        self.assertEqual(client.calls, [])


class TestEnsureLabels(unittest.TestCase):
    def test_creates_only_missing_labels(self) -> None:
        client = FakeClient(existing={"internal"})
        created = labels.ensure_labels(client)
        self.assertEqual(created, ["external", "ai-assisted"])
        self.assertEqual(
            client.existing, {"internal", "external", "ai-assisted"}
        )

    def test_existing_labels_are_not_recreated(self) -> None:
        client = FakeClient(existing=set(labels.LABELS))
        self.assertEqual(labels.ensure_labels(client), [])
        self.assertEqual(
            [call[0] for call in client.calls], ["ensure_label"] * 3
        )


class TestLoadReport(unittest.TestCase):
    def test_loads_report_with_pulls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(
                json.dumps(
                    {
                        "repo": "example/etsah",
                        "pulls": [{"number": 1, "group": "internal"}],
                    }
                ),
                encoding="utf-8",
            )
            data = labels.load_report(path)
            self.assertEqual(data["repo"], "example/etsah")
            self.assertEqual(data["pulls"][0]["number"], 1)

    def test_report_without_pulls_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(
                json.dumps({"repo": "example/etsah"}),
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit):
                labels.load_report(path)

    def test_report_without_repo_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps({"pulls": []}), encoding="utf-8")
            with self.assertRaises(SystemExit):
                labels.load_report(path)


class TestWorkflow(unittest.TestCase):
    def test_workflow_runs_weekly_and_can_write_labels(self) -> None:
        workflow = ROOT / ".github" / "workflows" / "contributor-report.yml"
        text = workflow.read_text(encoding="utf-8")
        self.assertIn('cron: "0 0 * * 1"', text)
        self.assertIn("issues: write", text)
        self.assertIn("pull-requests: write", text)
        self.assertIn("scripts/contributor_report.py", text)
        self.assertIn("scripts/label_contributors.py", text)
        self.assertIn("actions/upload-artifact@v4", text)


if __name__ == "__main__":
    unittest.main()
