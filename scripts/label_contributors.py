#!/usr/bin/env python3
"""Apply internal, external, and ai-assisted labels to Etsah pull requests.

The input is the JSON report produced by ``scripts/contributor_report.py``.
The script creates the three labels when they are missing, adds the labels
that match each pull request, and removes only its own stale labels. It never
removes labels owned by another workflow.

A token with ``issues: write`` is required to change labels. The weekly
GitHub Actions workflow supplies the repository token. Use ``--dry-run`` to
see the planned changes without writing to GitHub.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

API_ROOT = "https://api.github.com"
LABELS: dict[str, tuple[str, str]] = {
    "internal": ("0e8a16", "Maintainer or declared project automation"),
    "external": ("1d76db", "External contributor"),
    "ai-assisted": ("6f42c1", "Pull request discloses AI assistance"),
}
MANAGED_KEYS = frozenset(name.casefold() for name in LABELS)
GROUPS = frozenset({"internal", "external"})


class GitHubError(RuntimeError):
    """A GitHub API request failed."""


@dataclass(frozen=True)
class LabelSummary:
    scanned: int
    changed: int
    added: int
    removed: int
    unchanged: int


class GitHubClient:
    """Minimal GitHub REST client for labels on pull requests."""

    def __init__(self, repo: str, token: str) -> None:
        if "/" not in repo:
            raise ValueError(f"repository must be owner/name: {repo}")
        self.repo = repo
        self.token = token

    def _request(
        self,
        method: str,
        path: str,
        payload: Mapping[str, Any] | None = None,
        *,
        allow_404: bool = False,
    ) -> tuple[int, Any]:
        url = f"{API_ROOT}/repos/{self.repo}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "etsah-contributor-labels",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            url, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read()
                body = json.loads(raw) if raw else None
                return response.status, body
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            if exc.code == 404 and allow_404:
                return 404, None
            raise GitHubError(
                f"GitHub API {exc.code} for {method} {path}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise GitHubError(f"could not reach GitHub: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise GitHubError(f"GitHub returned invalid JSON for {path}") from exc

    def ensure_label(self, name: str, color: str, description: str) -> bool:
        """Create a label if it is missing. Return True when it was created."""
        quoted = urllib.parse.quote(name, safe="")
        status, _ = self._request("GET", f"/labels/{quoted}", allow_404=True)
        if status == 200:
            return False
        self._request(
            "POST",
            "/labels",
            {"name": name, "color": color, "description": description},
        )
        return True

    def labels(self, number: int) -> set[str]:
        _, body = self._request("GET", f"/issues/{number}/labels?per_page=100")
        if not isinstance(body, list):
            raise GitHubError(f"GitHub returned a non-list label response for #{number}")
        return {
            str(item["name"])
            for item in body
            if isinstance(item, dict) and item.get("name")
        }

    def add_labels(self, number: int, names: set[str]) -> None:
        if names:
            self._request(
                "POST",
                f"/issues/{number}/labels",
                {"labels": sorted(names)},
            )

    def remove_label(self, number: int, name: str) -> None:
        quoted = urllib.parse.quote(name, safe="")
        self._request(
            "DELETE",
            f"/issues/{number}/labels/{quoted}",
            allow_404=True,
        )


def desired_labels(pull: Mapping[str, Any]) -> set[str]:
    """Return the labels implied by one report row."""
    group = pull.get("group")
    if group not in GROUPS:
        raise ValueError(
            f"pull request #{pull.get('number')} has unknown group: {group!r}"
        )
    result = {str(group)}
    disclosure = pull.get("ai_disclosure") or []
    if not isinstance(disclosure, list):
        raise ValueError(
            f"pull request #{pull.get('number')} has a non-list ai_disclosure"
        )
    if disclosure:
        result.add("ai-assisted")
    return result


def plan_changes(current: set[str], desired: set[str]) -> tuple[set[str], set[str]]:
    """Return labels to add and managed labels to remove."""
    current_by_key = {name.casefold(): name for name in current}
    desired_by_key = {name.casefold(): name for name in desired}
    add = {
        name
        for key, name in desired_by_key.items()
        if key not in current_by_key
    }
    remove = {
        name
        for key, name in current_by_key.items()
        if key in MANAGED_KEYS and key not in desired_by_key
    }
    return add, remove


def select_pulls(
    pulls: Sequence[Mapping[str, Any]], scope: str
) -> list[Mapping[str, Any]]:
    """Select pull requests for the requested scope."""
    if scope == "all":
        return list(pulls)
    if scope == "open":
        return [pull for pull in pulls if pull.get("status") == "open"]
    raise ValueError(f"unknown scope: {scope}")


def apply_labels(
    client: GitHubClient,
    pulls: Sequence[Mapping[str, Any]],
    *,
    dry_run: bool = False,
) -> LabelSummary:
    """Apply labels to the selected pull requests."""
    scanned = changed = added = removed = unchanged = 0
    for pull in pulls:
        number = pull.get("number")
        if not isinstance(number, int) or number <= 0:
            raise ValueError(f"pull request has an invalid number: {number!r}")
        current = client.labels(number)
        desired = desired_labels(pull)
        add, remove = plan_changes(current, desired)
        scanned += 1
        if not add and not remove:
            unchanged += 1
            continue
        changed += 1
        added += len(add)
        removed += len(remove)
        changes: list[str] = []
        if add:
            changes.append("add " + ", ".join(sorted(add)))
        if remove:
            changes.append("remove " + ", ".join(sorted(remove)))
        prefix = "[dry-run] " if dry_run else ""
        print(f"{prefix}#{number}: {'; '.join(changes)}")
        if dry_run:
            continue
        client.add_labels(number, add)
        for name in sorted(remove):
            client.remove_label(number, name)
    return LabelSummary(scanned, changed, added, removed, unchanged)


def ensure_labels(client: GitHubClient) -> list[str]:
    """Create missing labels and return the names that were created."""
    created: list[str] = []
    for name, (color, description) in LABELS.items():
        if client.ensure_label(name, color, description):
            created.append(name)
    return created


def load_report(path: Path) -> dict[str, Any]:
    """Load and minimally validate a contributor report."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SystemExit(f"could not read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SystemExit(f"{path} must contain a JSON object")
    repo = data.get("repo")
    if not isinstance(repo, str) or "/" not in repo:
        raise SystemExit(f"{path} has no owner/name repo field")
    pulls = data.get("pulls")
    if not isinstance(pulls, list):
        raise SystemExit(
            f"{path} has no pulls array; regenerate it with contributor_report.py"
        )
    if not all(isinstance(pull, dict) for pull in pulls):
        raise SystemExit(f"{path} pulls must be a list of objects")
    return data


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("contributor-report.json"),
        help="JSON report from scripts/contributor_report.py",
    )
    parser.add_argument(
        "--repo",
        help="owner/name; defaults to the repo field in the report",
    )
    parser.add_argument(
        "--scope",
        choices=("all", "open"),
        default="all",
        help="which pull requests to label (default: all)",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"),
        help="GitHub token with issues: write (default: GITHUB_TOKEN or GH_TOKEN)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print planned changes without creating or applying labels",
    )
    args = parser.parse_args(argv)

    if not args.token:
        raise SystemExit("a GitHub token with issues: write is required")
    data = load_report(args.report)
    repo = args.repo or str(data["repo"])
    client = GitHubClient(repo, args.token)
    try:
        if args.dry_run:
            print("dry run: labels are not created")
        else:
            created = ensure_labels(client)
            if created:
                print("created labels: " + ", ".join(created))
        pulls = select_pulls(data["pulls"], args.scope)
        summary = apply_labels(client, pulls, dry_run=args.dry_run)
    except (GitHubError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        f"scanned {summary.scanned} pull requests; "
        f"{summary.changed} changed, {summary.added} labels added, "
        f"{summary.removed} labels removed, {summary.unchanged} unchanged"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
