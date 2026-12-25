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

`--save-snapshot` writes the raw GitHub data used by `--input`. The `--format json` output is the report itself. Both contain the same summary, author rows, external pull requests, and contributor totals as the Markdown report.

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

The script uses only the Python standard library. It does not change a pull request, a label, or a repository setting.
