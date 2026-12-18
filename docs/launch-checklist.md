# Launch checklist

Updated 2026-12-18 (JST). This page records what is done and what the owner still needs to do before a public announcement.

## Done

| Item | Status |
|---|---|
| Distribution name | `etsah` in `pyproject.toml`; version `0.7.0` |
| PyPI release workflow | `.github/workflows/publish.yml` uses PyPI Trusted Publishing; no token is stored |
| GitHub Pages | Enabled from `/docs`; playground at <https://ryujihashimoto.github.io/etsah/playground/> |
| Repository homepage | Set to the playground URL |
| Topics | Added `ai-agents`, `ai-safety`, `compliance`, `contracts`, `guardrails`, `llm`, `mcp`, `python`, `static-analysis` |
| Release | Tag `v0.7.0` and a draft GitHub Release are ready |
| Good first issues | #113–#117 are open with the `good first issue` label |
| Discussions | Enabled; welcome post at <https://github.com/RyujiHashimoto/etsah/discussions/118> |
| Private vulnerability reporting | Enabled |
| Contributor docs | `GOVERNANCE.md`, `ROADMAP.md`, and a revised `CONTRIBUTING.md` |

## Owner actions before announcing

1. Add the PyPI pending publisher for project `etsah`, owner `RyujiHashimoto`, repository `etsah`, workflow `publish.yml`, environment `pypi`. The steps are in [publishing.md](publishing.md).
2. Publish the draft GitHub Release `v0.7.0`. The `publish` workflow will build and upload the sdist and wheel.
3. Verify the public install:

   ```bash
   python3 -m venv /tmp/etsah-pypi-test
   /tmp/etsah-pypi-test/bin/pip install etsah==0.7.0
   /tmp/etsah-pypi-test/bin/etsah --help
   ```

4. Open the playground and run one check in a browser.
5. Post the announcement after the install works. Do not announce while `pip install etsah` still fails.

## Announcement draft

### Show HN

Title:

```text
Show HN: Etsah – contracts that catch unsafe AI-agent actions before they run
```

Text:

```text
Etsah is a contract language for AI agents. The agent declares effects (read, write, net, spend, emit) and approval gates. A separate checker rejects a flow whose effects do not match the operations it calls, a network target outside the allow list, or a precondition it can disprove. A passing check prints a canonical AST hash. Humans read a generated summary and a GUI, not only the source.

Try it without a checkout:

  pipx install etsah
  etsah --help

The repository has examples you can check, including a refund and a support reply. The browser playground is at https://ryujihashimoto.github.io/etsah/playground/.

The checker is static. It does not run cron, store remaining budget, or store idempotency keys. The pattern compiler emits reports, demos, and manifests, not API or database source. Line counts from the pattern compiler are estimates.

Etsah does not replace Python, Rust, or SQL. impl stays in the host language. The contract records what that code may do.

MIT. Ryuji Hashimoto (J-PROUT Inc.)
https://github.com/RyujiHashimoto/etsah
```

### Short post

```text
Etsah v0.7.0 is on PyPI: a contract language for AI agents. Declare effects and approvals; a separate checker catches unsafe automations before they run. Python 3.12/3.13, standard library only, MIT.

pipx install etsah
https://github.com/RyujiHashimoto/etsah
https://ryujihashimoto.github.io/etsah/playground/
```

## What not to claim

Do not say that Etsah enforces policy at runtime by itself. Do not say that `complete: true` in `security.json` means every runtime path is mediated. Do not say that the pattern compiler generates production API or database code. Do not say that the project has independent security review or a bug bounty.

## Metrics to watch

Use GitHub Insights and PyPI download stats. The useful funnel is:

`views -> playground visits -> PyPI installs -> issues -> pull requests -> merged pull requests`

A launch post is useful only if the first two steps work. Check the playground and `pipx install etsah` before posting.
