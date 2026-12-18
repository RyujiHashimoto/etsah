# Roadmap

Updated 2026-12-18. This is a direction, not a promise. Priorities can change when a security report or a useful contribution arrives.

## Now: v0.7.x

- Make the first five minutes work: `pipx install etsah`, the public playground, and a first check from the README.
- Keep the `good first issue` list current and respond to new contributors.
- Translate the core pattern, information-flow, and diagnostics documents into English or Japanese where one side is missing.
- Implement the `expense_claim` and `contract_review` patterns from [docs/design/expense-claim-contract-review.md](docs/design/expense-claim-contract-review.md).
- Add smoke tests for Windows and macOS, in addition to the existing Ubuntu CI.

## Next: v0.8

- Extend finance, legal, and compliance coverage with patterns that have `data_policy` and a labeled example.
- Publish the GitHub Action on the Marketplace and list the MCP server in an MCP registry.
- Add runnable integration examples for MCP clients, LangChain, LlamaIndex, and the OpenAI Agents SDK.
- Write two case studies with reproducible contracts: a support reply and an expense approval.
- Add a short threat model and a limitations page next to the information-flow documentation.

## Later

- Runtime guard integration for more agent frameworks, without claiming that the static checker enforces runtime behavior.
- A benchmark that separates estimated generated lines from measured development time.
- Independent review of the information-flow rules and the approval protocol.

## Non-goals

Etsah is not a general-purpose programming language, a code generator for API or database source, or a runtime policy engine by itself. The checker verifies a contract before an agent runs. Runtime enforcement belongs to the guard and to the application that calls it.

## How to influence this list

Open a Discussion in the Ideas category, or comment on an existing issue. A concrete use case with a small contract is more useful than a broad feature request.
