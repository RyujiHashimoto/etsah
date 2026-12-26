# Contributor report

`scripts/contributor_report.py` is a read-only audit of who contributes to Etsah. It answers two questions: which pull requests come from the maintainer and declared project automation, and which come from external contributors. It also records whether the pull-request body discloses an AI model.

## Run

```bash
python3 scripts/contributor_report.py --format markdown
```

The default repository is `RyujiHashimoto/etsah`. The script reads public data from the GitHub REST API. Set `GITHUB_TOKEN` or `GH_TOKEN` for a higher rate limit; the token needs no scopes for public data. Write the result to a file with `--output`:

```bash
python3 scripts/contributor_report.py --format markdown --output /tmp/etsah-contributor-report.md
```

For an offline or reproducible run, save a snapshot and pass it with `--input`:

```bash
python3 scripts/contributor_report.py --save-snapshot /tmp/etsah-snapshot.json --output /tmp/etsah-contributor-report.md
python3 scripts/contributor_report.py --input /tmp/etsah-snapshot.json --format markdown
```

`--save-snapshot` writes the raw GitHub data used by `--input`. The `--format json` output is the report itself. It contains the summary, author rows, every pull request with its `internal` or `external` group, the external subset, and contributor totals. The `pulls` array is what the label script reads; `external_pulls` remains a convenience subset.

## What the report counts

| Column | Meaning |
|---|---|
| Internal | The maintainer and the automation accounts declared in `project-identities.json`. |
| External | Every GitHub account not declared internal. This is the default. |
| AI disclosure | A model or tool named in the pull-request body, such as `ChatGPT`, `OpenAI Codex`, `Claude`, `Gemini`, `Grok`, `Cursor`, or `GitHub Copilot`. |
| Contributions | Commits on the default branch as reported by GitHub. It is not a pull-request count. |
| GitHub association | The value GitHub reports for the pull request, such as `FIRST_TIME_CONTRIBUTOR`, `CONTRIBUTOR`, `MEMBER`, or `OWNER`. |

## Limits

The report does not prove who operated an account. A GitHub login is an identity, not a person. An AI disclosure is self-reported: a blank entry means the body did not name a model, not that no AI was used. The report does not inspect commits for AI authorship, and it does not grant review or merge access.

The report script uses only the Python standard library. It does not change a pull request, a label, or a repository setting. The label script described below is the only part that writes to GitHub.

## Weekly automation

`.github/workflows/contributor-report.yml` runs every Monday at 00:00 UTC (09:00 JST) and can be started manually from the Actions tab. It:

1. generates `contributor-report.md`, `contributor-report.json`, and `contributor-snapshot.json`;
2. writes the first part of the Markdown report to the job summary;
3. applies the contributor labels; and
4. uploads all three files as the `contributor-report` artifact for 90 days.

The workflow needs `issues: write` and `pull-requests: write`. Without those permissions the repository token can read the report but cannot create labels. A manual run has two inputs: `scope` (`all` or `open`) and `dry_run` (report only). Scheduled runs use `scope=all` and `dry_run=false`.

## Labels

`scripts/label_contributors.py` reads the JSON report and applies three labels to pull requests:

| Label | Meaning |
|---|---|
| `internal` | The author is the maintainer or a declared automation account. |
| `external` | The author is not in `project-identities.json`. This is the default. |
| `ai-assisted` | The pull-request body names an AI model or tool. |

The script creates the labels if they are missing. It matches label names case-insensitively, so an existing `Internal` label is treated as `internal`. It adds the labels that match the report and removes only its own stale labels; it does not remove `bug`, `documentation`, or any other label. Run it locally with a token that has `issues: write`:

```bash
python3 scripts/label_contributors.py --report contributor-report.json --scope all
python3 scripts/label_contributors.py --report contributor-report.json --dry-run
```

The labels are a navigation aid, not proof of identity. The report remains the record, and a label does not grant review or merge access.
