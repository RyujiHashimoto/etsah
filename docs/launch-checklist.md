# Launch checklist

Updated 2026-12-18 (JST). This page records what is done and what the owner still needs to do before a public announcement.

## Done

| Item | Status |
|---|---|
| Distribution name | `etsah` in `pyproject.toml`; version `0.7.0` |
| PyPI | Published on 2026-12-18 (JST): <https://pypi.org/project/etsah/0.7.0/> |
| PyPI release workflow | `.github/workflows/publish.yml` uses PyPI Trusted Publishing; no token is stored. Run 50306613209 uploaded the sdist and wheel |
| PyPI install check | A fresh venv installed `etsah==0.7.0` from PyPI; `etsah check examples/refund_fixed.etsah` exited 0 with one warning |
| GitHub Pages | Enabled from `/docs`; playground at <https://ryujihashimoto.github.io/etsah/playground/> |
| Repository homepage | Set to the playground URL |
| Topics | Added `ai-agents`, `ai-safety`, `compliance`, `contracts`, `guardrails`, `llm`, `mcp`, `python`, `static-analysis` |
| Release | Tag `v0.7.0`; GitHub Release `Etsah v0.7.0` published on 2026-12-18 (JST) and marked Latest |
| Good first issues | #113–#117 are open with the `good first issue` label |
| Discussions | Enabled; welcome post at <https://github.com/RyujiHashimoto/etsah/discussions/118> |
| Private vulnerability reporting | Enabled |
| Contributor docs | `GOVERNANCE.md`, `ROADMAP.md`, and a revised `CONTRIBUTING.md` |

## Owner actions before announcing

1. Open the playground and run one check in a browser.
2. Post the announcement. The install now works; use the copy in [announcement-v0.7.0.md](announcement-v0.7.0.md).

The owner still controls the PyPI account, its 2FA, and the announcement. Release steps for the next version are in [publishing.md](publishing.md).

## Announcement copy

Ready-to-post copy for Hacker News, X, LinkedIn, and Reddit is in [announcement-v0.7.0.md](announcement-v0.7.0.md). It includes titles, a posting order, and a claims checklist. Post from the owner's account.

## What not to claim

Do not say that Etsah enforces policy at runtime by itself. Do not say that `complete: true` in `security.json` means every runtime path is mediated. Do not say that the pattern compiler generates production API or database code. Do not say that the project has independent security review or a bug bounty.

## Metrics to watch

Use GitHub Insights and PyPI download stats. The useful funnel is:

`views -> playground visits -> PyPI installs -> issues -> pull requests -> merged pull requests`

A launch post is useful only if the first two steps work. Check the playground and `pipx install etsah` before posting.
