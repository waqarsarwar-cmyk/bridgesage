# Contributing

BridgeSage is a local Python CLI. Contributions should stay inside the current
v0.1.0 scope: local records, explicit checks, and readable documentation.
Do not add network services, accounts, telemetry, or a required AI integration.
The license is the MIT License. Copyright (c) 2026 Waqar Sarwar. The public
maintainer is Waqar Sarwar. See `LICENSE`.

## Setup

Use Python 3.11 or newer. Hosted verification is recorded in the README.
Windows Python 3.11.9 and the unrun macOS Python 3.11 job are not trusted
release-artifact builds.

```sh
python -m venv .venv
# Windows: .venv\Scripts\activate
# POSIX: source .venv/bin/activate
python -m pip install -e ".[test]"
python -m pytest -q
python -m bridgesage --help
```

The optional `test` extra installs pytest. The installed command has no
required runtime dependencies beyond the Python standard library.

## Tests and examples

Run `python -m pytest -q` before submitting a behavior change. The synthetic
project in `examples/local-notes/` can be copied and run by its README.
Do not point tests or examples at private projects or real credentials.

## What not to commit

Do not commit `.bridgesage/` or a former `.sagedev/` directory, virtual environments, `.env` files, credentials, or
private keys. Those paths are listed in `.gitignore`. Generated handoffs and
reports can contain project text; review them before adding them to a commit.

## Pull requests

Describe the behavior change and how you tested it. Do not claim that
continuous integration passed unless you have an actual run. The workflow in
`.github/workflows/qa.yml` has hosted results recorded in the README for
94959ba805d91e70cc5215c77b48025eff36da5a. macOS Python 3.11 has not run.
Do not claim support for an operating system or Python version that the
change did not run.

See `SECURITY.md` for command and record hazards, and `CODE_OF_CONDUCT.md`
for how to work with other contributors.
