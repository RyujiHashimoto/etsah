#!/usr/bin/env python3
"""Read-only contributor report for Etsah.

The report separates the maintainer and declared project automation from
external contributors. It reads public GitHub data or a saved JSON
snapshot and records the AI disclosure in each pull request body. It
does not infer AI use from code style and does not change GitHub.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IDENTITIES = ROOT / "project-identities.json"
DEFAULT_REPO = "RyujiHashimoto/etsah"
API_ROOT = "https://api.github.com"

# Order matters: a specific model name wins over a generic label.
AI_MARKERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI Codex", re.compile(r"\b(?:OpenAI\s+)?Codex\b", re.IGNORECASE)),
    ("ChatGPT", re.compile(r"\bChatGPT\b", re.IGNORECASE)),
    ("Claude", re.compile(r"\bClaude\b", re.IGNORECASE)),
    ("Gemini", re.compile(r"\bGemini\b", re.IGNORECASE)),
    ("Grok", re.compile(r"\bGrok\b", re.IGNORECASE)),
    ("Cursor", re.compile(r"\bCursor\b", re.IGNORECASE)),
    ("GitHub Copilot", re.compile(r"\b(?:GitHub\s+)?Copilot\b", re.IGNORECASE)),
    (
        "AI assistance",
        re.compile(
            r"\bAI[- ]assisted\b|\bAI assistance\b|"
            r"\b(?:generated|prepared|written|translated|checked)\s+"
            r"(?:with|by)\s+(?:an?\s+)?AI\b",
            re.IGNORECASE,
        ),
    ),
)


def _string_set(value: Any, name: str) -> set[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise SystemExit(f"{name} must be a list of non-empty strings")
    return {item.strip() for item in value}


@dataclass(frozen=True)
class Identities:
    """The declared internal identities for this repository."""

    maintainers: frozenset[str]
    automation: frozenset[str]
    ai_assistants: tuple[Mapping[str, Any], ...] = ()

    @classmethod
    def load(cls, path: Path = DEFAULT_IDENTITIES) -> "Identities":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise SystemExit(f"identity file not found: {path}") from exc
        except OSError as exc:
            raise SystemExit(f"could not read identity file {path}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise SystemExit(f"identity file is not valid JSON: {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise SystemExit("identity file must contain a JSON object")
        if data.get("schema_version") != 1:
            raise SystemExit("identity file schema_version must be 1")
        maintainers = _string_set(data.get("maintainers"), "maintainers")
        automation = _string_set(data.get("automation"), "automation")
        overlap = maintainers & automation
        if overlap:
            raise SystemExit(
                "identity appears in both maintainers and automation: "
                + ", ".join(sorted(overlap))
            )
        assistants = data.get("ai_assistants", [])
        if not isinstance(assistants, list) or not all(
            isinstance(item, dict) for item in assistants
        ):
            raise SystemExit("ai_assistants must be a list of objects")
        return cls(frozenset(maintainers), frozenset(automation), tuple(assistants))


def identity_for(
    author: str, author_type: str, identities: Identities
) -> tuple[str, str]:
    """Return (group, role). An undeclared account is external by default."""
    if author in identities.maintainers:
        return "internal", "maintainer"
    if author in identities.automation:
        return "internal", "project automation"
    if author_type.lower() == "bot" or author.endswith("[bot]"):
        return "external", "external bot"
    return "external", "external contributor"


def ai_markers(body: str) -> list[str]:
    """Model and tool names explicitly disclosed in a pull request body."""
    if not body:
        return []
    return [label for label, pattern in AI_MARKERS if pattern.search(body)]


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class PullRequest:
    number: int
    author: str
    author_type: str = "User"
    author_association: str = "NONE"
    state: str = "unknown"
    merged: bool = False
    title: str = ""
    created_at: str = ""
    body: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "PullRequest":
        user = raw.get("user")
        if isinstance(user, dict):
            author = str(user.get("login") or "unknown")
            author_type = str(user.get("type") or "User")
        else:
            author = str(raw.get("author") or "unknown")
            author_type = str(raw.get("author_type") or "User")
        return cls(
            number=_as_int(raw.get("number")),
            author=author,
            author_type=author_type,
            author_association=str(raw.get("author_association") or "NONE"),
            state=str(raw.get("state") or "unknown"),
            merged=bool(raw.get("merged_at") or raw.get("merged")),
            title=str(raw.get("title") or ""),
            created_at=str(raw.get("created_at") or ""),
            body=str(raw.get("body") or ""),
        )


@dataclass
class Snapshot:
    repo: str
    pulls: list[PullRequest]
    contributors: list[Mapping[str, Any]] = field(default_factory=list)
    generated_at: str = ""


@dataclass
class AuthorStats:
    author: str
    group: str
    role: str
    pulls: int = 0
    merged: int = 0
    open: int = 0
    closed_unmerged: int = 0
    first_created: str = ""
    last_created: str = ""
    ai_markers: set[str] = field(default_factory=set)
    associations: set[str] = field(default_factory=set)


@dataclass
class Report:
    repo: str
    generated_at: str
    pulls: list[PullRequest]
    authors: list[AuthorStats]
    contributors: list[dict[str, Any]]
    summary: dict[str, Any]
    external_pulls: list[PullRequest]


def _now() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _status(pull: PullRequest) -> str:
    if pull.merged:
        return "merged"
    return pull.state


def build_report(snapshot: Snapshot, identities: Identities) -> Report:
    pulls = sorted(snapshot.pulls, key=lambda pull: (pull.number, pull.created_at))
    by_author: dict[str, AuthorStats] = {}
    for pull in pulls:
        group, role = identity_for(pull.author, pull.author_type, identities)
        stats = by_author.setdefault(
            pull.author, AuthorStats(pull.author, group, role)
        )
        stats.pulls += 1
        if pull.merged:
            stats.merged += 1
        elif pull.state == "open":
            stats.open += 1
        elif pull.state == "closed":
            stats.closed_unmerged += 1
        if pull.created_at:
            if not stats.first_created or pull.created_at < stats.first_created:
                stats.first_created = pull.created_at
            if not stats.last_created or pull.created_at > stats.last_created:
                stats.last_created = pull.created_at
        stats.ai_markers.update(ai_markers(pull.body))
        if pull.author_association:
            stats.associations.add(pull.author_association)

    authors = sorted(
        by_author.values(),
        key=lambda stats: (stats.group != "internal", -stats.pulls, stats.author.lower()),
    )
    external_pulls = [
        pull
        for pull in pulls
        if identity_for(pull.author, pull.author_type, identities)[0] == "external"
    ]
    external_authors = [stats for stats in authors if stats.group == "external"]
    total = len(pulls)
    merged = sum(1 for pull in pulls if pull.merged)
    open_count = sum(1 for pull in pulls if pull.state == "open" and not pull.merged)
    closed_unmerged = sum(
        1 for pull in pulls if pull.state == "closed" and not pull.merged
    )
    summary = {
        "total_pulls": total,
        "merged": merged,
        "open": open_count,
        "closed_unmerged": closed_unmerged,
        "internal_pulls": total - len(external_pulls),
        "external_pulls": len(external_pulls),
        "external_authors": len(external_authors),
        "external_merged": sum(stats.merged for stats in external_authors),
        "external_open": sum(stats.open for stats in external_authors),
        "external_ai_disclosed": sum(
            1 for pull in external_pulls if ai_markers(pull.body)
        ),
        "internal_ai_disclosed": sum(
            1
            for pull in pulls
            if identity_for(pull.author, pull.author_type, identities)[0] == "internal"
            and ai_markers(pull.body)
        ),
        "first_time_external_authors": sorted(
            {
                pull.author
                for pull in external_pulls
                if pull.author_association == "FIRST_TIME_CONTRIBUTOR"
            }
        ),
    }
    return Report(
        repo=snapshot.repo,
        generated_at=snapshot.generated_at or _now(),
        pulls=pulls,
        authors=authors,
        contributors=_contributor_rows(snapshot.contributors, identities),
        summary=summary,
        external_pulls=external_pulls,
    )


def _contributor_rows(
    raw: Iterable[Mapping[str, Any]], identities: Identities
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in raw:
        login = str(item.get("login") or "unknown")
        if login == "unknown":
            continue
        group, role = identity_for(login, str(item.get("type") or "User"), identities)
        rows.append(
            {
                "login": login,
                "contributions": _as_int(item.get("contributions")),
                "group": group,
                "role": role,
            }
        )
    rows.sort(
        key=lambda row: (
            row["group"] != "internal",
            -row["contributions"],
            row["login"].lower(),
        )
    )
    return rows


def _percent(part: int, total: int) -> str:
    return f"{part / total:.1%}" if total else "0.0%"


def _date(value: str) -> str:
    return value[:10] if value else "—"


def _md(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_markdown(report: Report) -> str:
    summary = report.summary
    lines = [
        "# Etsah contributor report",
        "",
        f"- Repository: `{report.repo}`",
        f"- Generated: `{report.generated_at}`",
        f"- Pull requests: **{summary['total_pulls']}** "
        f"({summary['merged']} merged, {summary['open']} open, "
        f"{summary['closed_unmerged']} closed without merge)",
        f"- Internal pull requests: **{summary['internal_pulls']}** "
        f"({_percent(summary['internal_pulls'], summary['total_pulls'])})",
        f"- External pull requests: **{summary['external_pulls']}** "
        f"({_percent(summary['external_pulls'], summary['total_pulls'])})",
        f"- External authors: **{summary['external_authors']}**",
        f"- External pull requests with an AI disclosure: "
        f"**{summary['external_ai_disclosed']}** of {summary['external_pulls']}",
        f"- Internal pull requests with an AI disclosure: "
        f"**{summary['internal_ai_disclosed']}** of {summary['internal_pulls']}",
        "",
        "## Pull requests by identity",
        "",
        "| Group | Role | Authors | PRs | Merged | Open | Closed without merge |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    role_rows: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"authors": 0, "pulls": 0, "merged": 0, "open": 0, "closed": 0}
    )
    for stats in report.authors:
        row = role_rows[(stats.group, stats.role)]
        row["authors"] += 1
        row["pulls"] += stats.pulls
        row["merged"] += stats.merged
        row["open"] += stats.open
        row["closed"] += stats.closed_unmerged
    for (group, role), row in sorted(
        role_rows.items(), key=lambda item: (item[0][0] != "internal", item[0][1])
    ):
        lines.append(
            f"| {group} | {role} | {row['authors']} | {row['pulls']} | "
            f"{row['merged']} | {row['open']} | {row['closed']} |"
        )

    lines += ["", "## External authors", ""]
    external_authors = [stats for stats in report.authors if stats.group == "external"]
    if external_authors:
        lines += [
            "| GitHub | PRs | Merged | Open | First PR | Last PR | AI disclosure | GitHub association |",
            "|---|---:|---:|---:|---|---|---|---|",
        ]
        for stats in external_authors:
            lines.append(
                f"| `{_md(stats.author)}` | {stats.pulls} | {stats.merged} | "
                f"{stats.open} | {_date(stats.first_created)} | "
                f"{_date(stats.last_created)} | "
                f"{_md(', '.join(sorted(stats.ai_markers)) or '—')} | "
                f"{_md(', '.join(sorted(stats.associations)) or '—')} |"
            )
    else:
        lines.append("No external authors.")

    lines += ["", "## External pull requests", ""]
    if report.external_pulls:
        lines += [
            "| PR | Author | Status | Created | AI disclosure | Title |",
            "|---:|---|---|---|---|---|",
        ]
        for pull in sorted(report.external_pulls, key=lambda item: item.number, reverse=True):
            markers = ", ".join(ai_markers(pull.body)) or "—"
            lines.append(
                f"| #{pull.number} | `{_md(pull.author)}` | {_status(pull)} | "
                f"{_date(pull.created_at)} | {_md(markers)} | {_md(pull.title)} |"
            )
    else:
        lines.append("No external pull requests.")

    lines += ["", "## Contributors", ""]
    if report.contributors:
        lines += [
            "| GitHub | Group | Role | Contributions |",
            "|---|---|---|---:|",
        ]
        for row in report.contributors:
            lines.append(
                f"| `{_md(row['login'])}` | {row['group']} | {row['role']} | "
                f"{row['contributions']} |"
            )
        lines += [
            "",
            "Contributions counts commits on the default branch as reported by GitHub. "
            "It is not a pull-request count.",
        ]
    else:
        lines.append("No contributor totals were available.")

    lines += [
        "",
        "## Notes",
        "",
        "- Internal accounts are listed in `project-identities.json`; every other account is external by default.",
        "- AI disclosure is read from the pull-request body. A dash means no explicit model name was found; it does not prove that no AI was used.",
        "- The report is read-only. It does not grant review or merge access.",
        "- Commit-only automation appears in the contributor table but not in the pull-request table.",
        "",
    ]
    return "\n".join(lines)


def report_to_dict(report: Report) -> dict[str, Any]:
    by_author = {stats.author: stats for stats in report.authors}

    def pull_data(pull: PullRequest) -> dict[str, Any]:
        stats = by_author.get(pull.author)
        return {
            "number": pull.number,
            "author": pull.author,
            "group": stats.group if stats else "external",
            "role": stats.role if stats else "external contributor",
            "status": _status(pull),
            "created_at": pull.created_at,
            "ai_disclosure": ai_markers(pull.body),
            "title": pull.title,
        }

    return {
        "repo": report.repo,
        "generated_at": report.generated_at,
        "summary": report.summary,
        "authors": [
            {
                "author": stats.author,
                "group": stats.group,
                "role": stats.role,
                "pulls": stats.pulls,
                "merged": stats.merged,
                "open": stats.open,
                "closed_unmerged": stats.closed_unmerged,
                "first_created": stats.first_created,
                "last_created": stats.last_created,
                "ai_disclosure": sorted(stats.ai_markers),
                "author_associations": sorted(stats.associations),
            }
            for stats in report.authors
        ],
        "pulls": [pull_data(pull) for pull in report.pulls],
        "external_pulls": [
            pull_data(pull)
            for pull in report.external_pulls
        ],
        "contributors": report.contributors,
    }


def render_json(report: Report) -> str:
    return json.dumps(report_to_dict(report), ensure_ascii=False, indent=2) + "\n"


def snapshot_to_data(snapshot: Snapshot) -> dict[str, Any]:
    return {
        "repo": snapshot.repo,
        "generated_at": snapshot.generated_at,
        "pulls": [
            {
                "number": pull.number,
                "user": {"login": pull.author, "type": pull.author_type},
                "author_association": pull.author_association,
                "state": pull.state,
                "merged": pull.merged,
                "title": pull.title,
                "created_at": pull.created_at,
                "body": pull.body,
            }
            for pull in snapshot.pulls
        ],
        "contributors": list(snapshot.contributors),
    }


def snapshot_from_data(data: Any, repo: str = DEFAULT_REPO) -> Snapshot:
    if isinstance(data, list):
        raw_pulls = data
        raw_contributors: Any = []
        snapshot_repo = repo
        generated_at = ""
    elif isinstance(data, dict):
        if "pulls" not in data:
            raise SystemExit(
                "snapshot must contain a pulls list; create one with --save-snapshot"
            )
        raw_pulls = data.get("pulls", [])
        raw_contributors = data.get("contributors", [])
        snapshot_repo = str(data.get("repo") or repo)
        generated_at = str(data.get("generated_at") or "")
    else:
        raise SystemExit("snapshot must be a JSON object or a list of pull requests")
    if not isinstance(raw_pulls, list) or not all(
        isinstance(item, dict) for item in raw_pulls
    ):
        raise SystemExit("snapshot pulls must be a list of objects")
    if not isinstance(raw_contributors, list) or not all(
        isinstance(item, dict) for item in raw_contributors
    ):
        raise SystemExit("snapshot contributors must be a list of objects")
    return Snapshot(
        repo=snapshot_repo,
        pulls=[PullRequest.from_mapping(item) for item in raw_pulls],
        contributors=raw_contributors,
        generated_at=generated_at,
    )


def _request_json(url: str, token: str | None) -> Any:
    headers = {
        "User-Agent": "etsah-contributor-report",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise SystemExit(f"GitHub API error {exc.code} for {url}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"could not reach GitHub: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"GitHub returned invalid JSON for {url}: {exc}") from exc


def fetch_pulls(repo: str, token: str | None = None) -> list[PullRequest]:
    pulls: list[PullRequest] = []
    for page in range(1, 101):
        batch = _request_json(
            f"{API_ROOT}/repos/{repo}/pulls?state=all&per_page=100&page={page}",
            token,
        )
        if not isinstance(batch, list):
            raise SystemExit("GitHub returned a non-list response for pull requests")
        pulls.extend(PullRequest.from_mapping(item) for item in batch)
        if len(batch) < 100:
            return pulls
    raise SystemExit("GitHub returned more than 10,000 pull requests; inspect the repository")


def fetch_contributors(repo: str, token: str | None = None) -> list[Mapping[str, Any]]:
    try:
        data = _request_json(
            f"{API_ROOT}/repos/{repo}/contributors?per_page=100", token
        )
    except SystemExit as exc:
        print(f"warning: contributor totals unavailable: {exc}", file=sys.stderr)
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=DEFAULT_REPO, help="owner/name on GitHub")
    parser.add_argument(
        "--input",
        type=Path,
        help="read a saved JSON snapshot instead of the GitHub API",
    )
    parser.add_argument(
        "--identities",
        type=Path,
        default=DEFAULT_IDENTITIES,
        help="path to project-identities.json",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"),
        help="GitHub token for a higher rate limit (default: GITHUB_TOKEN or GH_TOKEN)",
    )
    parser.add_argument(
        "--format", choices=("markdown", "json"), default="markdown"
    )
    parser.add_argument("--output", type=Path, help="write the report to this file")
    parser.add_argument(
        "--save-snapshot",
        type=Path,
        help="write the raw GitHub data for a later --input run",
    )
    args = parser.parse_args(argv)

    identities = Identities.load(args.identities)
    if args.input:
        try:
            data = json.loads(args.input.read_text(encoding="utf-8"))
        except OSError as exc:
            raise SystemExit(f"could not read {args.input}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{args.input} is not valid JSON: {exc}") from exc
        snapshot = snapshot_from_data(data, args.repo)
    else:
        snapshot = Snapshot(
            repo=args.repo,
            pulls=fetch_pulls(args.repo, args.token),
            contributors=fetch_contributors(args.repo, args.token),
            generated_at=_now(),
        )

    report = build_report(snapshot, identities)
    if args.save_snapshot:
        args.save_snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.save_snapshot.write_text(
            json.dumps(snapshot_to_data(snapshot), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
    text = render_json(report) if args.format == "json" else render_markdown(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
