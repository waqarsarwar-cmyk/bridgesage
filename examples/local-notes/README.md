# Local notes example

This is a synthetic notes project. It is not a real product and it has no users.
Copy this directory before running the commands so the example sources stay unchanged.

The walkthrough uses file and configuration checks. It does not authorize a
command. Command checks are documented in the repository README and must use
a trusted absolute executable path on your own machine.

Create `demo` by copying this directory, then run the commands from the
repository root:

```sh
# Windows PowerShell
Copy-Item -Recurse examples\local-notes demo
# POSIX
cp -a examples/local-notes demo
```

From the repository root, with BridgeSage installed:

```sh
python -m bridgesage --project demo init --name "Local notes"
python -m bridgesage --project demo context update --file demo/inputs/context-update.json
python -m bridgesage --project demo context decision add --file demo/inputs/decision.json
python -m bridgesage --project demo task create --file demo/inputs/prepare-notes.json
python -m bridgesage --project demo task create --file demo/inputs/review-notes.json
python -m bridgesage --project demo task update review-notes --file demo/inputs/status-ready.json
python -m bridgesage --project demo task update review-notes --file demo/inputs/status-in-progress.json
python -m bridgesage --project demo task update prepare-notes --file demo/inputs/status-ready.json
python -m bridgesage --project demo task update prepare-notes --file demo/inputs/status-in-progress.json
python -m bridgesage --project demo task update prepare-notes --file demo/inputs/status-implemented.json
python -m bridgesage --project demo task update prepare-notes --file demo/inputs/status-under-review.json
python -m bridgesage --project demo task verify prepare-notes
python -m bridgesage --project demo task approve prepare-notes --by "Example reviewer"
python -m bridgesage --project demo task update review-notes --file demo/inputs/status-in-progress.json
python -m bridgesage --project demo handoff generate --format compact
python -m bridgesage --project demo handoff generate --format detailed --output demo/handoff.md
python -m bridgesage --project demo report generate --type verification --task prepare-notes --format json
python -m bridgesage --project demo report generate --type progress --format markdown
python -m bridgesage --project demo report generate --type release --format markdown --output demo/release.md
```

The early move of `review-notes` to `in progress` is expected to fail until
`prepare-notes` is approved. Repeat that update after approval.

Review `demo/handoff.md` and `demo/release.md` before sharing them. They are
generated views of local records, not approval to publish.
