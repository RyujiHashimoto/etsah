# Agent contribution guide

Etsah is built so an AI agent can contribute without reading the whole compiler. This page is the shortest path from a clean checkout to a reviewable pull request. It is the companion to [AGENTS.md](../AGENTS.md), which holds the repository rules, and to [CONTRIBUTING.md](../CONTRIBUTING.md), which holds the review bar.

## What an agent may do without asking

- Read the repository, run the tests, and build the examples.
- Add or update a pattern manifest, a labeled example, tests, and documentation.
- Open a pull request from a topic branch.
- Fix a diagnostic message, a help text, or a documentation error.

## What needs the owner's approval

- Publishing to PyPI, pushing a release tag, or creating a GitHub Release.
- Posting an announcement, or listing the project in a registry or directory.
- Changing the meaning of the contract language in `etsah.py`.
- Force-pushing, deleting a branch, or rewriting history.
- Adding a third-party runtime dependency.

When in doubt, open an issue or a Discussion first. A small pull request is easier to review than a large one.

## The loop

Run these commands from the repository root. Python 3.12 or 3.13 is required; the runtime uses only the standard library.

```bash
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/python -m unittest discover -s tests
```

Pick a task. The `good first issue` label is the intended entry point.

```bash
gh issue list --label "good first issue"
```

Find an existing pattern before writing a new one.

```bash
python3 patterns/etsahc.py find "expense approval"
python3 patterns/etsahc.py find "契約 法務"
```

If the shape already exists, extend the pattern or add an example. If it does not, copy a manifest and rewrite it.

```bash
cd patterns
cp registry/approval.json registry/my_pattern.json
# Rewrite name, version, intent, tags, slots, effects, data_policy, artifacts,
# examples, and provenance.
python3 etsahc.py index
cd ..
```

Add a labeled example at `patterns/examples/<name>_policy.etsah`. It must apply the new pattern and declare the labels the pattern uses. Build it and read `security.json`.

```bash
python3 patterns/etsahc.py build patterns/examples/<name>_policy.etsah --out /tmp/<name>
cat /tmp/<name>/security.json
```

Run the full suite again, then check the diff for whitespace errors.

```bash
python3 -m unittest discover -s tests
git diff --check
```

## Definition of done for a pattern

A pattern is ready for review when all of these are true.

1. `patterns/registry/<name>.json` validates and has a one-sentence `intent`.
2. The pattern appears in `patterns/registry/index.json` after `python3 etsahc.py index`; the index is not edited by hand.
3. `patterns/examples/<name>_policy.etsah` applies the pattern and builds with `complete: true`.
4. `security.json` contains a specific guarantee, such as `no pii to emit(audit)`, not a blanket claim.
5. `tests/test_data_policy.py` has a positive build test and at least one fail-closed test.
6. `patterns/PATTERNS.md` and `docs/domain-coverage.md` describe the pattern and its limits.
7. The full test suite passes, and `etsah.py` is unchanged unless the contract language itself changed.
8. Sample data is fictional. There are no personal contact details, customer records, secrets, or company-internal material.

## What to put in the pull request

Use the pull request template. Include:

- The model or agent name, the operator, and the date.
- The commands you ran and their output, especially `etsahc.py build` and the full test suite.
- The two apps or specs the pattern was extracted from, and why the shared part is shared.
- What stayed in `custom`, and what the pattern deliberately does not check.
- The `security.json` guarantees and any `unresolved` items.

One pattern per pull request. A pattern that only one app uses stays in `custom`.

## Review

CI is the first reviewer. It runs the tests on Python 3.12 and 3.13, checks the composite action, and verifies that the playground copies are byte-identical. A maintainer then checks the intent, the scope, and the provenance. Mechanical checks are not repeated by hand.

If CI fails, read the failing job before changing the patch. Do not disable a test to make a pull request pass.

## Attribution

Put the author and date in the manifest's `provenance` field. In the pull request, name the model or agent and the person or organization operating it. Do not present an agent-written patch as human-written. Do not add a contributor's personal contact details to the repository.

The project identities are declared in [GOVERNANCE.md](../GOVERNANCE.md). An agent working through a maintainer account still names the model and the operator in the pull request.

## Safety

Etsah checks contracts; it does not execute the agent. A contribution must not imply that the checker enforces runtime behavior. Do not add a claim that a build prevents every prompt injection, every data leak, or every unsafe tool call. State the guarantee that `security.json` actually reports, and keep the limits visible.
