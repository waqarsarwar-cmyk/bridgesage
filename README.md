# SageDev OSS

SageDev 0.1.0 initializes local projects and manages their context.
It requires Python 3.11 or newer.
The installed CLI uses only the standard library and works offline.

## Install and try it

From this checkout in an activated virtual environment, run

```sh
python -m pip install -e .
sagedev --help
python -m sagedev --version
mkdir demo
sagedev --project demo init --name "Demo"
```

Use `sagedev init --name "Demo"` inside the target directory instead to use
the current directory. Both entry points accept the same options. Put
`--project PATH` before `init`. Choose an existing directory without symlinks,
junctions or parent traversal. Names must be printable and nonblank.

Initialization creates UTF-8 schema 1 records in `.sagedev/project.json`
and `.sagedev/context.json`, plus empty `tasks/`, `decisions/`, `reports/`
and `handoffs/` directories under `.sagedev/`. It stages the complete directory
locally before renaming it. Use one writer at a time. Any existing
`.sagedev` is preserved. Inspect incomplete or damaged records manually.
Keep local records private and review them before sharing.

Errors go to stderr. Exit codes are 0 for success, 2 for invalid arguments,
3 for a missing project record, 4 for an existing workspace or destination and 6 for
storage errors or unsafe links.

## Tests

Install the development extra with `python -m pip install -e ".[test]"`
and run `python -m pytest -q`.


## Manage project context

```sh
sagedev --project demo status
sagedev --project demo context show
sagedev --project demo context update --file context-update.json
sagedev --project demo context decision add --file decision.json
sagedev --project demo context export --format markdown
sagedev --project demo context export --format json --output context-export.json
```

Updates accept a UTF-8 JSON object with schema version 1. For example, save
the following as `context-update.json`.

```json
{"schema_version": 1, "status": "In progress", "objectives": ["Work offline"]}
```

Each update targets one record. Provide any of `objectives`, `requirements`,
`constraints` and `status` to update the context. Provide `name` or
`description` to update the project, for example
`{"schema_version": 1, "description": "Local demo"}`. Omitted fields are
preserved. A supplied list replaces that list in full. Use `[]` to clear a
list and an empty string to clear the description. Project ID, creation time
and prior decisions are retained. Text fields accept printable single-line text.

A decision file contains the following fields.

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

Use a fresh canonical UUID for each decision. Duplicate IDs are refused.
Dates and approval times must be UTC. The reviewer label records a declaration
of approval. SageDev does not authenticate that identity.

`context show` displays Markdown. Exports include project, context and approved
decisions. The JSON export is a snapshot. Use the partial update format above
to make changes. Output defaults to stdout. `--output` accepts a new file
outside `.sagedev` with an existing parent. Relative file arguments are
resolved from the current working directory. New exports and decisions use
atomic creation on a local filesystem that supports hard links. Review exports
before sharing.


## Manage tasks

```sh
sagedev --project demo task create --file task.json
sagedev --project demo task list --status pending
sagedev --project demo task show example
sagedev --project demo task update example --file patch.json
sagedev --project demo task approve example --by "Reviewer"
sagedev --project demo task reject example --by "Reviewer" --reason "Rework required"
sagedev --project demo status
```

A create file is a UTF-8 JSON object. New tasks start pending at revision 1.

```json
{
  "schema_version": 1,
  "id": "example",
  "title": "Check the output",
  "objective": "Confirm the expected output",
  "scope": ["Check the local output"],
  "out_of_scope": ["Remote checks"],
  "dependencies": [],
  "criteria": [{"id": "output", "description": "Output matches", "required": true}],
  "blockers": [],
  "next_step": "Compare the output"
}
```

Create requires `schema_version`, `id`, `title` and `objective`. Other shown
fields are optional, with empty defaults. IDs use lowercase ASCII letters,
digits, hyphens and underscores and start with a letter or digit. Use unique
criterion IDs within each task and retain them when editing the same criteria.
Dependencies name existing tasks. They must be acyclic and approved before work
starts. Task commands return JSON. The list is sorted by ID. Project status shows
task counts, next steps and blockers.

An update file must include `schema_version: 1` and the fields you want to
change. For example, use `{"schema_version":1,"status":"ready"}`. Omitted fields
are preserved and supplied lists replace their earlier values. Changes to title,
objective, scope, out-of-scope items, dependencies or criteria increment the
revision. Changes to next step, blockers or status leave the revision unchanged.
Approved tasks are immutable. Use a follow-up task for changes.

| From | Allowed destinations |
|---|---|
| pending | ready, deferred |
| ready | in progress, blocked, deferred |
| in progress | implemented, blocked, deferred |
| blocked | ready, in progress, deferred |
| implemented | under review, in progress |
| under review | approved or rejected through explicit review, in progress |
| rejected | in progress, deferred |
| deferred | pending, ready |

To append manually declared evidence through `task update`, submit a file
like this separately from substantive fields.

```json
{
  "schema_version": 1,
  "evidence": [
    {"criterion_id": "output", "revision": 1, "outcome": "passed", "note": "Compared output by hand"}
  ]
}
```

Each entry must target the current revision and use `passed` or `failed`.
Older evidence remains visible as history and cannot satisfy approval. The
latest current-revision entry for each required criterion must pass before
approval. Review commands apply only to tasks under review. Rejection
requires a reason and is kept in the review history during rework. The
reviewer label and manual evidence are declarations. SageDev does not
authenticate reviewer identity or independently verify manual claims.
Creating a task requires a local filesystem that supports hard links for
atomic creation.


## Generate a handoff

```sh
sagedev --project demo handoff generate --format compact
sagedev --project demo handoff generate --format detailed --output handoff.md
```

Both formats summarize the project, constraints, approved decisions and task
states. They prioritize next actions and blockers. Compact includes task IDs
and evidence counts. Detailed adds scope, criteria, evidence outcomes, review
history and relative record paths. Task groups and IDs have a stable order.
Tasks with blockers or unapproved dependencies stay out of the suggested
next actions.

For example, a compact handoff might include the following.

```markdown
## Next actions

- `example` — recorded next step: Compare the output

## Current work and review

- `example` — Check the output · in progress
```

Output is UTF-8 Markdown. The default is stdout. An explicit output path must
name a new file outside `.sagedev` and use an existing parent directory.
Relative paths are resolved from the current directory. File publication
requires hard-link support. Handoffs leave local records unchanged.

Review content before sharing. Evidence and approvals are declarations.
Revision labels distinguish current from stale entries. They cannot establish
freshness or authenticate a reviewer. Handoffs omit evidence notes and never
run tests, inspect source files or scan for secrets.
