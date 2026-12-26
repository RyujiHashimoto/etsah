"""Contributor report: identity classes, AI disclosure, and rendering."""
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

import contributor_report as report


def _pull(
    number: int,
    author: str,
    *,
    state: str = "closed",
    merged: bool = False,
    association: str = "NONE",
    body: str = "",
    title: str = "Change",
    created: str = "2026-12-01T00:00:00Z",
    author_type: str = "User",
) -> dict:
    return {
        "number": number,
        "user": {"login": author, "type": author_type},
        "author_association": association,
        "state": state,
        "merged_at": "2026-12-02T00:00:00Z" if merged else None,
        "title": title,
        "created_at": created,
        "body": body,
    }


class TestIdentities(unittest.TestCase):
    def setUp(self) -> None:
        self.identities = report.Identities(
            maintainers=frozenset({"owner"}),
            automation=frozenset({"cursoragent", "cursor[bot]", "app/cursor"}),
        )

    def test_owner_is_internal_maintainer(self) -> None:
        self.assertEqual(
            report.identity_for("owner", "User", self.identities),
            ("internal", "maintainer"),
        )

    def test_automation_is_internal_even_when_it_is_a_bot(self) -> None:
        self.assertEqual(
            report.identity_for("cursor[bot]", "Bot", self.identities),
            ("internal", "project automation"),
        )

    def test_app_cursor_is_internal_automation(self) -> None:
        self.assertEqual(
            report.identity_for("app/cursor", "Bot", self.identities),
            ("internal", "project automation"),
        )

    def test_unknown_account_is_external_by_default(self) -> None:
        self.assertEqual(
            report.identity_for("someone", "User", self.identities),
            ("external", "external contributor"),
        )

    def test_external_bot_is_external(self) -> None:
        self.assertEqual(
            report.identity_for("dependabot[bot]", "Bot", self.identities),
            ("external", "external bot"),
        )

    def test_repository_identity_file_matches_governance(self) -> None:
        data = json.loads(
            (ROOT / "project-identities.json").read_text(encoding="utf-8")
        )
        self.assertEqual(data["schema_version"], 1)
        self.assertIn("RyujiHashimoto", data["maintainers"])
        self.assertIn("cursoragent", data["automation"])
        self.assertIn("cursor[bot]", data["automation"])
        self.assertIn("app/cursor", data["automation"])
        governance = (ROOT / "GOVERNANCE.md").read_text(encoding="utf-8")
        for login in data["maintainers"] + data["automation"]:
            self.assertIn(f"`{login}`", governance)
        mindmesh_ids = {item["mindmesh_id"] for item in data["ai_assistants"]}
        self.assertEqual(
            mindmesh_ids, {"manus", "grok", "claude", "dot", "genspark", "muse"}
        )
        for mindmesh_id in mindmesh_ids:
            self.assertIn(f"`{mindmesh_id}`", governance)

    def test_overlap_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "identities.json"
            path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "maintainers": ["owner"],
                        "automation": ["owner"],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit):
                report.Identities.load(path)


class TestAIDisclosure(unittest.TestCase):
    def test_template_heading_is_not_a_disclosure(self) -> None:
        self.assertEqual(
            report.ai_markers("## If an AI wrote this patch\n- Model and date"), []
        )

    def test_codex_disclosure(self) -> None:
        markers = report.ai_markers("Prepared with AI assistance (Codex).")
        self.assertIn("OpenAI Codex", markers)
        self.assertIn("AI assistance", markers)

    def test_chatgpt_disclosure(self) -> None:
        self.assertIn(
            "ChatGPT",
            report.ai_markers("Prepared using OpenAI’s ChatGPT coding assistant."),
        )

    def test_blank_body(self) -> None:
        self.assertEqual(report.ai_markers(""), [])


class TestReport(unittest.TestCase):
    def setUp(self) -> None:
        self.identities = report.Identities(
            maintainers=frozenset({"owner"}),
            automation=frozenset({"cursoragent", "cursor[bot]"}),
        )
        self.pulls = [
            _pull(1, "owner", merged=True, association="OWNER", body="Internal change."),
            _pull(
                2,
                "cursoragent",
                state="open",
                association="NONE",
                body="Prepared with Cursor.",
            ),
            _pull(
                3,
                "outside",
                merged=True,
                association="FIRST_TIME_CONTRIBUTOR",
                body="Prepared with AI assistance (Codex).",
            ),
            _pull(
                4,
                "another",
                state="open",
                merged=False,
                association="CONTRIBUTOR",
                body="No model named.",
            ),
        ]

    def _report(self) -> report.Report:
        snapshot = report.Snapshot(
            "example/etsah",
            [report.PullRequest.from_mapping(pull) for pull in self.pulls],
            [
                {"login": "owner", "contributions": 10, "type": "User"},
                {"login": "cursoragent", "contributions": 5, "type": "User"},
                {"login": "outside", "contributions": 1, "type": "User"},
            ],
            "2026-12-26T00:00:00Z",
        )
        return report.build_report(snapshot, self.identities)

    def test_summary_counts(self) -> None:
        result = self._report()
        self.assertEqual(result.summary["total_pulls"], 4)
        self.assertEqual(result.summary["internal_pulls"], 2)
        self.assertEqual(result.summary["external_pulls"], 2)
        self.assertEqual(result.summary["external_authors"], 2)
        self.assertEqual(result.summary["external_merged"], 1)
        self.assertEqual(result.summary["external_open"], 1)
        self.assertEqual(result.summary["external_ai_disclosed"], 1)
        self.assertEqual(result.summary["first_time_external_authors"], ["outside"])

    def test_external_pull_list(self) -> None:
        result = self._report()
        self.assertEqual([pull.number for pull in result.external_pulls], [3, 4])
        self.assertEqual(result.external_pulls[0].author, "outside")

    def test_contributors_are_classified(self) -> None:
        result = self._report()
        by_login = {row["login"]: row for row in result.contributors}
        self.assertEqual(by_login["owner"]["group"], "internal")
        self.assertEqual(by_login["cursoragent"]["role"], "project automation")
        self.assertEqual(by_login["outside"]["group"], "external")

    def test_markdown_contains_external_sections(self) -> None:
        text = report.render_markdown(self._report())
        self.assertIn("# Etsah contributor report", text)
        self.assertIn("## External authors", text)
        self.assertIn("`outside`", text)
        self.assertIn("OpenAI Codex", text)
        self.assertIn("| external | external contributor |", text)

    def test_json_round_trip(self) -> None:
        data = report.report_to_dict(self._report())
        self.assertEqual(data["summary"]["total_pulls"], 4)
        self.assertEqual(data["external_pulls"][0]["number"], 3)
        self.assertEqual(json.loads(report.render_json(self._report()))["repo"], "example/etsah")

    def test_json_lists_all_pulls_with_group_and_role(self) -> None:
        data = report.report_to_dict(self._report())
        by_number = {pull["number"]: pull for pull in data["pulls"]}
        self.assertEqual(len(data["pulls"]), 4)
        self.assertEqual(by_number[1]["group"], "internal")
        self.assertEqual(by_number[1]["role"], "maintainer")
        self.assertEqual(by_number[3]["group"], "external")
        self.assertEqual(by_number[3]["role"], "external contributor")
        self.assertIn("OpenAI Codex", by_number[3]["ai_disclosure"])

    def test_snapshot_round_trip(self) -> None:
        snapshot = report.Snapshot(
            "example/etsah",
            [report.PullRequest.from_mapping(pull) for pull in self.pulls],
            [{"login": "owner", "contributions": 10, "type": "User"}],
            "2026-12-26T00:00:00Z",
        )
        restored = report.snapshot_from_data(report.snapshot_to_data(snapshot))
        self.assertEqual(restored.repo, "example/etsah")
        self.assertEqual(len(restored.pulls), 4)
        self.assertEqual(restored.pulls[0].author, "owner")

    def test_cli_reads_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            snapshot_path = directory / "snapshot.json"
            identities_path = directory / "identities.json"
            snapshot_path.write_text(
                json.dumps({"repo": "example/etsah", "pulls": self.pulls}),
                encoding="utf-8",
            )
            identities_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "maintainers": ["owner"],
                        "automation": ["cursoragent", "cursor[bot]"],
                    }
                ),
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = report.main(
                    [
                        "--input",
                        str(snapshot_path),
                        "--format",
                        "json",
                        "--identities",
                        str(identities_path),
                    ]
                )
            self.assertEqual(code, 0)
            data = json.loads(stdout.getvalue())
            self.assertEqual(data["summary"]["total_pulls"], 4)
            self.assertEqual(data["summary"]["external_pulls"], 2)


if __name__ == "__main__":
    unittest.main()
