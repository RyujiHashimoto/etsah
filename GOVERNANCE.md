# Governance

Etsah is an open-source project under the MIT License. The maintainer is Ryuji Hashimoto (J-PROUT Inc.). The maintainer makes the final decision on releases, security reports, and changes to the contract language.

## Roles

| Role | Responsibility |
|---|---|
| Maintainer | Release, security response, final review, repository settings |
| Reviewer | Pattern review, documentation review, reproduction of bugs |
| Contributor | Pull requests, issues, discussions, examples, translations |

Reviewers are contributors who have had several careful pull requests merged and who agree to review a specific area, such as the pattern registry or the English documentation. The maintainer grants review access; it is not required to contribute.

## Project identities

The project distinguishes the maintainer and declared project automation from external contributors. The machine-readable list is [project-identities.json](project-identities.json); the table below explains each entry.

| Identity | Class | Role | GitHub rights | MindMesh ID |
|---|---|---|---|---|
| `RyujiHashimoto` | Internal — maintainer | Final decisions on releases, security, and changes to the contract language; review and merge | Repository owner | — |
| `cursoragent`, `cursor[bot]`, `app/cursor` | Internal — project automation | Cursor-assisted commits, reviews, and issues; treated as automation identities in the contributor report | Not reviewers; no merge rights declared here | — |
| `Manus` | Internal — AI assistant | Research, implementation, tests, and pull-request drafts | Works through the maintainer's GitHub account; the pull-request body discloses the model | `manus` |
| `Grok Bot` | Internal — AI assistant | Language-development coordination, review, and issue triage | No linked GitHub account | `grok` |
| `Claude` | Internal — AI advisor | Review and analysis | No linked GitHub account | `claude` |
| `ChatGPT` | Internal — AI advisor | Reasoning and discussion | No linked GitHub account | `dot` |
| `Genspark` | Internal — AI advisor | Research and synthesis | No linked GitHub account | `genspark` |
| `Mac Muse` | Internal — AI advisor | Local assistance on the maintainer's Mac | No linked GitHub account | `muse` |

The maintainer is the only human with final decision rights. An AI assistant, automation account, or bot does not review or merge its own change. A pull request written with an AI assistant says which model was used and who operated it, as described under [AI-assisted contributions](#ai-assisted-contributions).

External contributors are every GitHub account not listed in this table. An account is external by default. A contributor with several merged pull requests may be invited as a reviewer, but that invitation does not make the account part of the maintainer or automation group.

The table records declared project identities; GitHub does not verify who operates an account. If an account is transferred, shared, or compromised, update [project-identities.json](project-identities.json) and this table in the same pull request.

A MindMesh registration is a directory entry, not a verified connection. It does not grant GitHub access.

## Checking external participation

The repository includes a read-only report:

```bash
python3 scripts/contributor_report.py --format markdown
```

It reads public pull requests and contributor totals, classifies each author with the table above, and records the AI disclosure in the pull-request body. It does not infer AI use from code style. Use `--save-snapshot` to record a snapshot and `--input snapshot.json` to replay it. Use `--format json` for machine-readable output. The report is a snapshot; rerun it instead of committing its output. See [docs/contributor-report.md](docs/contributor-report.md).

`.github/workflows/contributor-report.yml` runs the report every Monday at 00:00 UTC (09:00 JST) and on manual dispatch. It uploads the Markdown report, JSON report, and raw snapshot as an artifact, then applies `internal`, `external`, and `ai-assisted` labels through `scripts/label_contributors.py`. The labels are a navigation aid; the report remains the record. The workflow needs `issues: write` and `pull-requests: write`. A label does not grant review or merge access.

## How decisions are made

Most changes need a pull request, a green CI run, and a maintainer review. The review bar for a new pattern is in [CONTRIBUTING.md](CONTRIBUTING.md).

A change to syntax, types, effects, or preconditions also updates `SPEC.md` and `SPEC.en.md` in the same pull request. A change that makes existing `.etsah` files fail is a major change.

Security reports follow [SECURITY.md](SECURITY.md). Do not open a public issue for a vulnerability.

## Becoming a reviewer

A contributor may be invited to review after three or more merged pull requests in one area, or after a sustained series of useful reviews. The invitation names the area and the expected response time. A reviewer can step back at any time.

## AI-assisted contributions

AI-assisted pull requests are welcome. The pull request says which model was used and what was generated. A human is responsible for the change and for the test output. Human review is required before merge.

## Changes to this document

Open a pull request that explains the problem the change solves. The maintainer merges it after CI passes and after any affected reviewer has had a chance to comment.
