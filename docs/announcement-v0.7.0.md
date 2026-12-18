# Announcement copy for v0.7.0

Ready-to-post English copy for the first public announcement. Every claim here was checked against the v0.7.0 tree on 2026-12-18 (JST): PyPI install, playground, 27 patterns, and 590 passing tests.

Post in this order: Hacker News, X, LinkedIn, then Reddit on the next day. The Hacker News post is the one that needs a person watching the thread.

## Hacker News (Show HN)

Recommended title:

```text
Show HN: Etsah – A static checker for AI agent permissions and approvals
```

Alternate titles:

```text
Show HN: Etsah – A contract language for AI agents
Show HN: Etsah – Declare what an AI agent may do, before it runs
```

Text post:

```text
I built Etsah, a small language for writing down what an AI agent may do, and a checker that rejects the contract before the agent runs.

Most agent safety sits in the prompt or in a runtime filter. The prompt can be ignored, and a runtime filter sees the action only after the agent has decided to take it. Etsah makes the boundary a static artifact: a deterministic checker reads it, and a human can read the summary.

A task declares its effects (read, write, net, spend, emit), the human gate for external actions, the hosts it may reach, and preconditions. The checker rejects an external email or payment with no approval gate, a host outside the allow list, effects that do not match the calls, a precondition it can prove false, and a pii/secret value that reaches an outbound sink. A failing check exits 1 before anything is sent or charged.

This is the smallest version of the idea:

  # rejected: external mail with no gate
  task draft_reply(ticket_id: Id) -> Bool
    eff read(tickets), emit(mail)

  # accepted once the contract names a human gate
  task draft_reply(ticket_id: Id) -> Bool
    eff read(tickets), emit(mail)
    gate approve_reply

The checker is Python, standard library only, and does not call a model. The same package ships an MCP guard that applies the contract to each tools/call and a signed, expiring approval for ASK calls.

v0.7.0 is on PyPI. There is a static playground, 27 app patterns, and 590 tests.

  pipx install etsah
  etsah check examples/refund_fixed.etsah

What it does not do: it is not a runtime sandbox, it does not run cron or store budgets or idempotency keys, and the pattern compiler emits reports and demos rather than API or database code. It records the contract; the implementation stays in Python, Rust, or SQL. Alpha, MIT.

I would value feedback on the effect model and on what a contract should cover for MCP tools.

https://github.com/RyujiHashimoto/etsah
https://ryujihashimoto.github.io/etsah/playground/
```

Notes for the poster:

- Submit as a text post. Keep the two-space indentation on the code block; Hacker News renders it as code.
- Do not add "please upvote" or ask friends to upvote. Answer technical questions in the thread.
- If someone asks "why not Cedar/OPA", point to `docs/en/comparison.md` rather than arguing in the thread.
- If the checker has a real gap they name, say so and open an issue.

## X / Twitter thread

Post 1:

```text
Most AI agent safety lives in the prompt or a runtime filter. The prompt can be ignored; the filter runs late. Etsah is a small contract language plus a static checker that rejects unsafe agent actions before they run. v0.7.0 is on PyPI.
```

Post 2:

```text
Example: a task that reads a ticket and sends email is rejected with E-POLICY until it names a human approval gate. The same check rejects a host outside the allow list and a secret that reaches an outbound sink.
```

Post 3:

```text
The checker is deterministic: Python 3.12/3.13, standard library only, no model call. The package also ships an MCP guard that applies the contract to each tools/call, signed one-time approvals, a browser playground, and 27 app patterns.
```

Post 4:

```text
Not a runtime sandbox. It does not run cron, store budgets, or store idempotency keys. It is the contract layer; the implementation stays in your language. MIT.

pipx install etsah
https://github.com/RyujiHashimoto/etsah
https://ryujihashimoto.github.io/etsah/playground/
```

## LinkedIn

```text
AI agents are getting good at taking actions. The hard part is no longer writing the action; it is agreeing, in advance, what the agent is allowed to do.

I built Etsah around that idea. It is a small contract language for AI agents. A task declares its effects (read, write, net, spend, emit), the human approval gate for external actions, the network hosts it may reach, and preconditions. A separate, deterministic checker rejects the contract if an external email has no gate, a host is not allowlisted, or a secret can reach an outbound sink.

The check happens before the agent runs. It is static, written in Python with no dependencies, and does not call a model. The same package includes an MCP guard and signed, expiring approvals.

v0.7.0 is on PyPI, with a browser playground, 27 app patterns, and 590 tests. MIT.

If you build agents that send mail, move money, or touch customer data, I would like to know what your contract needs to cover.

https://github.com/RyujiHashimoto/etsah
```

## Reddit (r/Python, next day)

Title:

```text
Etsah: a contract language for AI agents, written in Python with no dependencies
```

Body:

```text
I released Etsah 0.7.0 on PyPI. It is a small language for declaring what an AI agent may do, plus a checker that runs before the agent.

A contract declares effects (read, write, net, spend, emit), human approval gates, network hosts, preconditions, and information-flow labels. The checker rejects an external email or payment with no gate, a host outside the allow list, effects that do not match the calls, a provably false precondition, and a pii/secret value that reaches an outbound sink. `etsah check` exits 1 on errors. `etsah guard` wraps an MCP server and applies the contract to each tools/call.

Implementation notes: Python 3.12/3.13, standard library only, no parser generator. The tree has 590 tests, run with unittest. The checker never executes the agent and never sends anything.

It is not a runtime sandbox. It does not run cron, store budgets, or store idempotency keys, and the pattern compiler emits reports and demos rather than API or database source.

Repo: https://github.com/RyujiHashimoto/etsah
Playground: https://ryujihashimoto.github.io/etsah/playground/

I would appreciate feedback on the effect model and on the diagnostics, especially from anyone who has wrapped MCP tools with a policy layer.
```

## One-line descriptions

For GitHub, Product Hunt, directories, or a profile:

```text
Etsah: declare what your AI agent may do, and reject the contract before it runs.
```

```text
Contracts for AI agents, checked before execution. Python, standard library only, MIT.
```

## Claims checklist

Safe to say:

- Published on PyPI as `etsah`, version 0.7.0.
- Python 3.12 and 3.13, standard library only at runtime.
- 590 tests pass with `python3 -m unittest discover -s tests`.
- 27 pattern manifests.
- Static checker; it does not execute the agent, send mail, or move money.
- MCP guard and signed, expiring, one-time approvals.
- MIT license.

Do not say:

- That Etsah enforces policy at runtime by itself.
- That `complete: true` in `security.json` means every runtime path is mediated.
- That the pattern compiler generates production API or database code.
- That the project has an independent security review or a bug bounty.
- That it stops every prompt injection. It checks the contract; it does not sanitize model input.

## Before posting

1. `curl -sS -o /dev/null -w '%{http_code}' https://pypi.org/pypi/etsah/json` returns 200.
2. `python3 -m venv /tmp/etsah-post && /tmp/etsah-post/bin/pip install etsah==0.7.0` succeeds.
3. The playground loads and one check runs.
4. The GitHub Release `Etsah v0.7.0` is marked Latest.
