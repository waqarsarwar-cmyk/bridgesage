# SageDev OSS

SageDev 0.1.0 initializes local project records. It requires Python 3.11 or newer.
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
3 for a missing project directory, 4 for an existing workspace and 6 for
storage errors or unsafe links.

## Tests

Install the development extra with `python -m pip install -e ".[test]"`
and run `python -m pytest -q`.
