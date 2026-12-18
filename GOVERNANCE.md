# Governance

Etsah is an open-source project under the MIT License. The maintainer is Ryuji Hashimoto (J-PROUT Inc.). The maintainer makes the final decision on releases, security reports, and changes to the contract language.

## Roles

| Role | Responsibility |
|---|---|
| Maintainer | Release, security response, final review, repository settings |
| Reviewer | Pattern review, documentation review, reproduction of bugs |
| Contributor | Pull requests, issues, discussions, examples, translations |

Reviewers are contributors who have had several careful pull requests merged and who agree to review a specific area, such as the pattern registry or the English documentation. The maintainer grants review access; it is not required to contribute.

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
