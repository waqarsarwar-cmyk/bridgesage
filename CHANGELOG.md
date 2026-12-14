# Changelog

## Unreleased

Core QA now runs automatically for Ubuntu Python 3.11.18, Ubuntu Python
3.14.11, Windows Python 3.11, Windows Python 3.14.11, and macOS Python
3.14.11. macOS Python 3.11 is a separate manually triggered compatibility
check. It remains unverified because hosted runners were not acquired, and
it is outside the established verification matrix. The published v0.1.0
verification results are unchanged. The workflow actions are pinned to
releases that run on Node.js 24. This section does not claim that the new
workflow has passed.

## 0.1.0 — 2026-12-14

First GitHub release. PyPI is not used.

The local CLI can initialize a project, update context, record decisions,
manage task lifecycle and dependencies, verify file and configuration checks,
run explicitly authorized commands, approve or reject work, and generate
handoffs and reports. It stores records locally, does not require an agent,
and has no third-party runtime dependencies.

Python 3.11 or newer is required. Hosted verification of
94959ba805d91e70cc5215c77b48025eff36da5a:

- Ubuntu, Python 3.11.18: 228 passed, 7 skipped
- Windows, Python 3.11.9: 235 passed
- Ubuntu, Python 3.14.11: 228 passed, 7 skipped
- Windows, Python 3.14.11: 235 passed
- macOS, Python 3.14.11: 228 passed, 7 skipped
- macOS, Python 3.11: not run; no hosted runner was acquired

The seven skips are Windows-only path checks. Windows Python 3.11.9 does not
include the CVE-2026-115557 denylist and is a compatibility check only.
These results are not an independent security audit, and they do not mean
that every job in the matrix passed.

The license is the MIT License, copyright 2026 Waqar Sarwar. The publication
history uses the approved noreply Git identity.

The product name is BridgeSage. The open-source edition is BridgeSage OSS.
The package and command are `bridgesage`, and project records use
`.bridgesage`. Development before this rename used the name SageDev. Those
historical records were not rewritten.
