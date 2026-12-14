# BridgeSage OSS

Open-source toolkit for reliable AI-assisted software development.

BridgeSage is a local command-line tool for keeping software project records next
to the code. It tracks context, decisions, tasks, checks, approvals, handoffs,
and reports in a `.bridgesage` directory. It does not require an account, a
network connection, or an AI subscription.

The Python package and the CLI command are `bridgesage`. Version 0.1.0 is
distributed from
<https://github.com/waqarsarwar-cmyk/bridgesage>. PyPI is not required.
Python 3.11 or newer is required.

## The problem

Project decisions and task state often live in chat transcripts. A later
session cannot tell which statements were checked, which files changed, or who
recorded an approval. Copying that history between tools loses the distinction
between a claim and evidence.

## The approach

BridgeSage stores UTF-8 JSON records in the project tree and prints derived
Markdown or JSON views. Five modules share one storage layer:

| Module | What it does |
|---|---|
| Context Manager | Objectives, requirements, constraints, status, decisions, and export |
| Task Manager | IDs, scope, dependencies, lifecycle, criteria, and explicit approval |
| Task Verifier | File, configuration, and explicitly authorized command checks |
| Handoff Generator | Compact or detailed Markdown for the next session |
| Report Generator | Implementation, verification, progress, issues, release, and handoff reports |

The CLI calls application functions. Those functions use shared models and
storage. The core does not call an AI provider, and an agent is not part of
the package. See [docs/agents.md](docs/agents.md) for working with Codex,
Cursor, or no agent at all.

## Install

Release 0.1.0 is installed from GitHub. PyPI is not used.

```sh
python -m pip install https://github.com/waqarsarwar-cmyk/bridgesage/releases/download/v0.1.0/bridgesage-0.1.0-py3-none-any.whl
```

The tagged source archive is an alternative:

```sh
python -m pip install https://github.com/waqarsarwar-cmyk/bridgesage/archive/refs/tags/v0.1.0.tar.gz
```

From a checkout:

```sh
python -m pip install -e ".[test]"
python -m bridgesage --help
python -m bridgesage --version
```

The `bridgesage` command is equivalent to `python -m bridgesage`. The test extra
installs pytest. Runtime dependencies are empty. There is no published package
index entry yet. An offline reinstall, when setuptools is already installed,
needs `--no-build-isolation`. An isolated build cannot see that installed copy
when no package index is available.

Create a project in an existing directory that is not reached through a
symlink, junction, or parent-directory escape:

```sh
python -m bridgesage --project demo init --name "Demo"
```

`--project` comes before the command. The default project is the current
directory. Initialization writes schema 1 records under `.bridgesage/` and does
not replace an existing workspace.

## Quick start

The synthetic project in [examples/local-notes](examples/local-notes/README.md)
covers context, a decision, task lifecycle, a failed dependency transition,
file and configuration verification, explicit approval, a handoff, and reports.
Copy it to `demo` and run the commands in that README. Those commands were
executed in an isolated temporary directory during documentation verification.

## Context

```sh
python -m bridgesage --project demo status
python -m bridgesage --project demo context show
python -m bridgesage --project demo context update --file context-update.json
python -m bridgesage --project demo context decision add --file decision.json
python -m bridgesage --project demo context export --format markdown
python -m bridgesage --project demo context export --format json --output context-export.json
```

An update is a UTF-8 JSON object with `schema_version` 1. Include any of
`objectives`, `requirements`, `constraints`, and `status` for the context, or
`name` and `description` for the project. Omitted fields stay as they are. A
list you supply replaces that list. `[]` clears a list, and `""` clears the
description. Text must be printable and single-line.

```json
{"schema_version": 1, "status": "In progress", "objectives": ["Work offline"]}
```

Decisions use a new canonical UUID. Times must be UTC. The reviewer field is a
label, not an authenticated identity.

```json
{
  "schema_version": 1,
  "id": "2fc60b0f-af4c-463b-8ad6-d535fd924981",
  "text": "Keep project records local",
  "rationale": "The project must work offline",
  "date": "2026-12-14T00:00:00Z",
  "approval": {
    "reviewer": "Project maintainer",
    "time": "2026-12-14T00:00:00Z",
    "revision": 1,
    "decision": "approved",
    "rationale": "Meets the offline requirement"
  }
}
```

Exports default to stdout. `--output` must be a new file outside `.bridgesage`.

## Tasks

```sh
python -m bridgesage --project demo task create --file task.json
python -m bridgesage --project demo task list --status pending
python -m bridgesage --project demo task show example
python -m bridgesage --project demo task update example --file patch.json
python -m bridgesage --project demo task approve example --by "Reviewer"
python -m bridgesage --project demo task reject example --by "Reviewer" --reason "Rework required"
```

New tasks start at `pending`, revision 1. Create requires `schema_version`,
`id`, `title`, and `objective`.

```json
{
  "schema_version": 1,
  "id": "example",
  "title": "Check the output",
  "objective": "Confirm the expected output",
  "scope": ["Check the local output"],
  "out_of_scope": ["Remote checks"],
  "criteria": [{"id": "output", "description": "Output matches", "required": true}],
  "next_step": "Compare the output"
}
```

IDs use lowercase letters, digits, hyphens, and underscores, and start with a
letter or digit. Dependencies must already exist, must not cycle, and must be
approved before a task enters `in progress`, `implemented`, `under review`,
`approved`, or `rejected`.

| From | Allowed destinations |
|---|---|
| pending | ready, deferred |
| ready | in progress, blocked, deferred |
| in progress | implemented, blocked, deferred |
| blocked | ready, in progress, deferred |
| implemented | under review, in progress |
| under review | approved or rejected through explicit review, or in progress |
| rejected | in progress, deferred |
| deferred | pending, ready |

An update contains `schema_version` and the fields to change. Title, objective,
scope, out-of-scope items, dependencies, and criteria increment the revision.
Status, blockers, and next step do not. Approved tasks are immutable; open a
follow-up task instead. `task update` cannot approve or reject.

Manual evidence is submitted without those substantive fields:

```json
{
  "schema_version": 1,
  "evidence": [
    {"criterion_id": "output", "revision": 1, "outcome": "passed", "note": "Compared output by hand"}
  ]
}
```

The entry must target the current revision and use `passed` or `failed`.
Manual evidence does not satisfy a criterion that has checks.

## Verification

```sh
python -m bridgesage --project demo task show example
python -m bridgesage --project demo task verify example
python -m bridgesage --project demo task verify example --allow-commands
```

Checks are optional. A file or configuration check can look like this. The
command below is a shape, not a path that exists on every computer. Replace
the executable with a trusted absolute path and inspect `task show` before
using `--allow-commands`.

```json
{
  "id": "local",
  "description": "Local project checks",
  "required": true,
  "checks": [
    {"id": "readme", "type": "file", "path": "README.md"},
    {"id": "mode", "type": "config", "path": "settings.json", "keys": ["build", "offline"], "expected": true},
    {"id": "smoke", "type": "command", "cwd": ".", "argv": ["C:/path/to/python.exe", "-c", "print(42)"], "timeout": 30}
  ]
}
```

Paths are project-relative and use forward slashes. Configuration checks read
at most 1 MiB of UTF-8 JSON and compare a scalar with exact JSON types.
Command checks reject shells and Windows batch files, disable shell parsing,
close stdin, and forward only `SystemRoot` and `WINDIR` when those variables
exist. The default timeout is 30 seconds and the maximum is 300. Output byte
counts are capped at 16 KiB per stream. Raw output is discarded. A timeout
stops the direct child only. Descendant processes can continue. There is no
sandbox.

Exit 0 means required criteria passed. Exit 5 means a command was skipped
because `--allow-commands` was omitted, and it takes precedence over exit 1.
Exit 1 means a required criterion did not pass. Verification does not change
task status. Approved tasks are not modified.

## Handoffs and reports

```sh
python -m bridgesage --project demo handoff generate --format compact
python -m bridgesage --project demo handoff generate --format detailed --output handoff.md
python -m bridgesage --project demo report generate --type progress --format markdown
python -m bridgesage --project demo report generate --type verification --task example --format json
python -m bridgesage --project demo report generate --type release --format markdown --output release.md
```

Handoff formats are `compact` and `detailed`. Report types are
`implementation`, `verification`, `progress`, `issues`, `release`, and
`handoff`. Formats are `markdown` and `json`. `implementation` and
`verification` require `--task`. The other types reject `--task`.

These views do not run checks, approve work, or establish freshness. A release
report states that release readiness is unestablished. Review the text before
sharing it.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success, including verification when required criteria pass |
| 1 | Verification finished with a required criterion not passing |
| 2 | Invalid input |
| 3 | Missing project or record |
| 4 | Conflict, including an existing destination or an illegal transition |
| 5 | Command authorization was required and not granted |
| 6 | Storage failure, including an unsafe link |

Errors go to stderr. Verification JSON for a nonzero result also goes to stderr.

## Limitations

- Records are not authenticated. A reviewer name is text stored in a file.
- One writer should update a project at a time. Concurrent hostile changes are
  outside the checks.
- Authorized commands are trusted code. BridgeSage does not contain their
  descendant processes.
- Evidence can be stale after a revision or a metadata change. A passing result
  is not a proof of current correctness or security.
- Reports and handoffs can repeat sensitive project text.
- Each JSON record and input is limited to 8 MiB. A larger write fails before
  replacing the existing record. Windows paths must use local drives.

## License

BridgeSage is released under the MIT License. Copyright (c) 2026 Waqar Sarwar.
The public maintainer is Waqar Sarwar. See [LICENSE](LICENSE).

## Development

[CONTRIBUTING.md](CONTRIBUTING.md) covers the local test install.
[SECURITY.md](SECURITY.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) describe
hazards and contributor conduct. Core QA at
[.github/workflows/qa.yml](.github/workflows/qa.yml) runs on pushes and
pull requests. It builds, installs, and tests Ubuntu Python 3.11.18,
Ubuntu Python 3.14.11, Windows Python 3.11, Windows Python 3.14.11, and
macOS Python 3.14.11. macOS Python 3.11 is not in that matrix. The manual
workflow at
[.github/workflows/extended-compatibility.yml](.github/workflows/extended-compatibility.yml)
covers only that combination. Hosted runners were not acquired for it on
repeated attempts, so it remains unverified and outside the established
verification matrix. This change does not claim a new passing run.

Historical v0.1.0 results are unchanged. Hosted results for
94959ba805d91e70cc5215c77b48025eff36da5a are:

| Environment | Result |
|---|---|
| Ubuntu, Python 3.11.18 | 228 passed, 7 skipped |
| Windows, Python 3.11.9 | 235 passed |
| Ubuntu, Python 3.14.11 | 228 passed, 7 skipped |
| Windows, Python 3.14.11 | 235 passed |
| macOS, Python 3.14.11 | 228 passed, 7 skipped |
| macOS, Python 3.11 | Not run |

The seven skips are Windows-only path checks. macOS Python 3.11 did not run
because no hosted runner was acquired. These results are not an independent
security audit, and they do not mean that every job in the matrix passed.
The v0.1.0 commit `b88b6aa1d7f4111be2bf923184cf48f162f431b0` ran that same
six-job workflow. Five jobs succeeded, and the macOS Python 3.11 job was
cancelled before a runner started it. The 3.14 jobs request 3.14.11, which
includes the
certificate denylist from CVE-2026-115557. The patched 3.11 release is
3.11.18. The GitHub Actions Python manifest currently publishes that release
for Linux only, so the Windows and macOS 3.11 jobs are not pinned to it.
Those jobs keep the certificate risk of an unpatched interpreter. They are
compatibility checks only and must not produce trusted release artifacts.
Before building, the workflow installs hash-pinned pip 26.2.2 and then
upgrades pip to 26.2.2 or newer. The verified project environment uses pip
26.3.1. Earlier 26.x releases are affected by published installer advisories,
including the certificate-bundle issue fixed in 26.2.2. Pip is not a
BridgeSage runtime dependency.
