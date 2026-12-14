"""Argument parsing and terminal output."""

import argparse
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from . import context, handoff, reports, storage, tasks, verifier
from .application import initialize
from .errors import InvalidInput, BridgeSageError
from .models import TASK_STATUSES


def _task_arguments(commands: argparse._SubParsersAction) -> None:
    task = commands.add_parser("task", help="manage local tasks")
    actions = task.add_subparsers(dest="action", required=True)
    create = actions.add_parser("create", allow_abbrev=False)
    create.add_argument("--file", type=Path, required=True)
    listing = actions.add_parser("list", allow_abbrev=False)
    listing.add_argument("--status", choices=TASK_STATUSES)
    show = actions.add_parser("show", allow_abbrev=False)
    show.add_argument("id")
    verify = actions.add_parser("verify", allow_abbrev=False)
    verify.add_argument("id")
    verify.add_argument("--allow-commands", action="store_true",
                        help="inspect task show first. Trust every command. No sandbox.")
    update = actions.add_parser("update", allow_abbrev=False)
    update.add_argument("id")
    update.add_argument("--file", type=Path, required=True)
    for action in ("approve", "reject"):
        review = actions.add_parser(action, allow_abbrev=False)
        review.add_argument("id")
        review.add_argument("--by", required=True)
        if action == "reject":
            review.add_argument("--reason", required=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bridgesage", description="Manage local BridgeSage project records.", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"bridgesage {version('bridgesage')}")
    parser.add_argument("--project", default=".", metavar="PATH",
                        help="existing project directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="initialize .bridgesage", allow_abbrev=False)
    init.add_argument("--name", required=True, help="project name")
    commands.add_parser("status", help="show local project status")
    context_parser = commands.add_parser("context", help="manage local project context")
    actions = context_parser.add_subparsers(dest="action", required=True)
    actions.add_parser("show", help="show the current context")
    update = actions.add_parser("update", help="apply a partial JSON update", allow_abbrev=False)
    update.add_argument("--file", required=True, type=Path)
    export = actions.add_parser("export", help="export context", allow_abbrev=False)
    export.add_argument("--format", choices=("markdown", "json"), required=True)
    export.add_argument("--output", type=Path)
    decision = actions.add_parser("decision", help="record approved decisions")
    decision_actions = decision.add_subparsers(required=True)
    add = decision_actions.add_parser("add", allow_abbrev=False)
    add.add_argument("--file", required=True, type=Path)
    _task_arguments(commands)
    handoff_parser = commands.add_parser("handoff", help="generate a local project handoff")
    handoff_actions = handoff_parser.add_subparsers(required=True)
    generate = handoff_actions.add_parser("generate", allow_abbrev=False)
    generate.add_argument("--format", choices=("compact", "detailed"), required=True)
    generate.add_argument("--output", type=Path)
    report = commands.add_parser("report", help="generate a read-only project report")
    report_actions = report.add_subparsers(required=True)
    report_generate = report_actions.add_parser("generate", allow_abbrev=False)
    report_generate.add_argument("--type", choices=reports.REPORT_TYPES, required=True)
    report_generate.add_argument("--format", choices=reports.REPORT_FORMATS, required=True)
    report_generate.add_argument("--task")
    report_generate.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if not args.project.strip() or "\x00" in args.project:
            raise InvalidInput("provide a valid project directory")
        root = Path(args.project)
        if args.command == "task" and args.action == "verify":
            code, results = verifier.verify_task(root, args.id, allow_commands=args.allow_commands)
            if code:
                print(storage.json_text(results), file=sys.stderr, end="")
            else:
                _write_stdout(storage.json_text(results))
            return code
        _run(root, args)
    except (OSError, UnicodeError):
        print("bridgesage: could not write terminal output", file=sys.stderr)
        return 6
    except BridgeSageError as exc:
        print(f"bridgesage: {exc}", file=sys.stderr)
        return exc.exit_code
    return 0


def _run(root: Path, args: argparse.Namespace) -> None:
    if args.command == "init":
        initialize(root, args.name)
        print("Initialized .bridgesage")
    elif args.command == "status":
        project_status = context.format_status(*context.get_status(root))
        records = tasks.list_tasks(root)
        approved = {task.id for task in records if task.status == "approved"}
        counts = [f"{s}: {sum(t.status == s for t in records)}" for s in TASK_STATUSES]
        lines = [f"Task count: {len(records)}", *counts]
        for task in records:
            if task.status == "approved":
                continue
            if task.next_step:
                lines.append(f"{task.id} next step: {task.next_step}")
            waiting = [dep for dep in task.dependencies if dep not in approved]
            if waiting:
                lines.append(f"{task.id} awaiting dependency approval: " + ", ".join(waiting))
            lines.extend(f"{task.id} blocker: {blocker}" for blocker in task.blockers)
        _write_stdout(project_status + "\n".join(lines) + "\n")
    elif args.command == "task":
        _run_task(root, args)
    elif args.command == "handoff":
        rendered = handoff.render_handoff(handoff.collect_handoff(root), args.format)
        if args.output is None:
            _write_stdout(rendered)
        else:
            storage.write_export(args.output, rendered)
    elif args.command == "report":
        report = reports.collect_report(root, args.type, args.task)
        rendered = reports.render_report(report, args.format)
        if args.output is None:
            _write_stdout(rendered)
        else:
            storage.write_export(args.output, rendered)
    elif args.action == "update":
        context.update_context(root, storage.read_input(args.file))
        print("Updated context")
    elif args.action == "decision":
        decision = context.add_decision(root, storage.read_input(args.file))
        print(f"Added decision {decision.id}")
    else:
        snapshot = context.get_context(root)
        content = context.render_context(snapshot, getattr(args, "format", "markdown"))
        if getattr(args, "output", None) is None:
            _write_stdout(content)
        else:
            storage.write_export(args.output, content)


def _run_task(root: Path, args: argparse.Namespace) -> None:
    if args.action == "list":
        records = tasks.list_tasks(root, args.status)
        _write_stdout(storage.json_text([asdict(record) for record in records]))
        return
    if args.action == "show":
        record = tasks.get_task(root, args.id)
    elif args.action == "create":
        record = tasks.create_task(root, storage.read_input(args.file))
    elif args.action == "update":
        record = tasks.update_task(root, args.id, storage.read_input(args.file))
    else:
        record = tasks.review_task(root, args.id, reviewer=args.by, reason=getattr(args, "reason", None))
    _write_stdout(storage.json_text(asdict(record)))


def _write_stdout(content: str) -> None:
    # Preserve Unicode when an export is redirected on Windows.
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(content)
    else:
        stream.write(content.encode("utf-8"))
        stream.flush()
