# Security policy

Etsah is a local prototype: a contract checker and a pattern compiler. It does not run a hosted agent, and it does not hold customer data.

## Reporting

Use GitHub private vulnerability reporting:

<https://github.com/RyujiHashimoto/etsah/security/advisories/new>

Private reporting is enabled for this repository. Do not open a public issue with exploit detail, payloads, or proof-of-concept steps. If the private form is unavailable, open a public issue that names only the component and the impact, and ask the maintainer for a private channel.

There is no bug bounty.

## What to include

- The commit or version you ran, and the command (`etsah check`, `etsahc build`, or a test).
- Which component is affected: the contract checker (`etsah.py`), the pattern compiler (`patterns/etsahc.py`), or generated HTML.
- The impact: for example, a check that accepts a spec the design says must fail, or a demo page that treats untrusted spec text as HTML in an unexpected way.
- Whether the behavior is on `main` or only on an open pull request.

## Scope

In scope: this repository's checker, pattern compiler, and the HTML they generate.

Out of scope: applications people build with Etsah, third-party services named in sample specs (they are fictional stand-ins), and vulnerabilities in dependencies. The prototype depends only on the Python standard library.

## Supported versions

Tags `v0.1.0` through `v0.7.0` exist, and each has a GitHub Release. Security fixes apply to the `main` branch.

| Version | Status |
|---|---|
| `main` | Alpha. Reports welcome |
| `v0.7.0` | Current release |
| `v0.1.0` through `v0.6.0` | Previous releases |
