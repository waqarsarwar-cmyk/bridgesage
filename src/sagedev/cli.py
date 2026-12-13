"""Argument parsing and terminal output."""

import argparse
import sys
from importlib.metadata import version
from pathlib import Path

from . import context, storage
from .application import initialize
from .errors import InvalidInput, SageDevError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sagedev", description="Manage local SageDev project records.", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"sagedev {version('sagedev')}")
    parser.add_argument("--project", default=".", metavar="PATH",
                        help="existing project directory (default: current directory)")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="initialize .sagedev", allow_abbrev=False)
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
    args = parser.parse_args(argv)
    try:
        if not args.project.strip() or "\x00" in args.project:
            raise InvalidInput("provide a valid project directory")
        _run(Path(args.project), args)
    except (OSError, UnicodeError):
        print("sagedev: could not write terminal output", file=sys.stderr)
        return 6
    except SageDevError as exc:
        print(f"sagedev: {exc}", file=sys.stderr)
        return exc.exit_code
    return 0


def _run(root: Path, args: argparse.Namespace) -> None:
    if args.command == "init":
        initialize(root, args.name)
        print("Initialized .sagedev")
    elif args.command == "status":
        _write_stdout(context.format_status(*context.get_status(root)))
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


def _write_stdout(content: str) -> None:
    # Preserve Unicode when an export is redirected on Windows.
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(content)
    else:
        stream.write(content.encode("utf-8"))
        stream.flush()
