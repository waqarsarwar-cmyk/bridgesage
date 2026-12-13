"""Argument parsing and terminal output."""

import argparse
import sys
from importlib.metadata import version
from pathlib import Path

from .application import initialize
from .errors import InvalidInput, SageDevError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sagedev", description="Manage local SageDev project records.", allow_abbrev=False
    )
    parser.add_argument("--version", action="version", version=f"sagedev {version('sagedev')}")
    parser.add_argument("--project", default=".", metavar="PATH",
                        help="existing project directory (default: current directory)")
    commands = parser.add_subparsers(required=True)
    init = commands.add_parser("init", help="initialize .sagedev", allow_abbrev=False)
    init.add_argument("--name", required=True, help="project name")
    args = parser.parse_args(argv)
    try:
        if not args.project.strip() or "\x00" in args.project:
            raise InvalidInput("provide a valid project directory")
        initialize(Path(args.project), args.name)
    except SageDevError as exc:
        print(f"sagedev: {exc}", file=sys.stderr)
        return exc.exit_code
    print("Initialized .sagedev")
    return 0
