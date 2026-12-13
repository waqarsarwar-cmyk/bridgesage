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
