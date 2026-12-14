# Using BridgeSage with different agents

BridgeSage is a local command-line program. It does not call an AI service, does
not require an AI subscription, and does not include a provider integration.
A person can use every command without an agent.

Codex and Cursor are separate editing tools. Either one can change the project
and run `bridgesage`. BridgeSage does not detect which tool is running, and it does
not grant either tool permission to approve work or execute commands.

## What to carry between sessions

Project memory lives in `.bridgesage/` inside the project directory. A handoff is
a derived summary. It is not a new record of approval.

Before ending a session:

1. Update the task status, blockers, and next step so they match the work.
2. Run verification only for checks you have inspected. Pass `--allow-commands`
   only for that invocation, after reading `task show`.
3. Generate a detailed handoff. Review it before sharing.
4. Leave approval for an explicit `task approve` or `task reject`. A handoff
   cannot approve a task.

When another person, Codex, or Cursor continues:

1. Read the handoff, `bridgesage status`, and `task show` for the active task.
2. Treat reviewer labels and manual evidence as declarations. They are not
   authenticated identities.
3. Repeat verification after relevant files change. Older evidence can be stale.
4. Continue from the recorded next step. Do not infer that a previous agent
   finished unpublished work.

## Switching tools

Use the same checkout and the same `.bridgesage` directory. Do not keep a second
project record in a chat transcript and expect BridgeSage to import it. If two
writers update the project at once, the single-writer storage rules do not
make that safe.

Generated reports and handoffs omit command output. They can still repeat
task text, so review them before pasting them into a chat or another tool.
