"""The `tangent` command. Heavy imports stay inside the commands that need them."""

import argparse
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from .models import TangentError
from .source import UI_COMMAND


def _serve(_args: argparse.Namespace) -> int:
    from .server import build_server

    build_server(os.environ, Path.cwd(), Path.home()).run()
    return 0


def _init(args: argparse.Namespace) -> int:
    from .setup import CONFIG_SNIPPETS, init_project

    print("\n".join(init_project(Path.cwd(), claude_hook=args.claude_hook)))
    print(f"\n{CONFIG_SNIPPETS}\n\nSee the map:\n  {UI_COMMAND}")
    return 0


def _ui(args: argparse.Namespace) -> int:
    from .project import DATA_DIR, DB_NAME, resolve_project

    project = ""  # none: the overview of all projects
    if args.path:
        folder = Path(args.path).expanduser().resolve()
        if not folder.is_dir():
            raise TangentError(f"{folder} isn't a folder.")
        found = resolve_project({}, [], folder, Path.home())
        if not (found / DATA_DIR / DB_NAME).exists():
            raise TangentError(f"Nothing has been recorded for {found} yet.")
        project = str(found)
    if not (find_spec("streamlit") and find_spec("streamlit_flow")):
        raise TangentError(f"The map needs Streamlit. Run:\n  {UI_COMMAND}")
    app = Path(__file__).parent / "ui" / "app.py"
    return subprocess.call([
        sys.executable, "-m", "streamlit", "run", str(app),
        "--server.address", "localhost",
        "--server.showEmailPrompt", "false",
        "--browser.gatherUsageStats", "false",
        "--theme.base", "light",
        "--theme.primaryColor", "#2563eb",
        "--theme.baseFontSize", "17",
        "--client.toolbarMode", "minimal",
        "--", *([project] if project else []),
    ])  # fmt: skip


def _hook(_args: argparse.Namespace) -> int:
    from .rules import HOOK_LINE

    print(HOOK_LINE)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tangent", description="Keep track of where your AI agent discussions branch."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run the MCP server (your agent starts this)")
    serve.set_defaults(run=_serve)
    init = commands.add_parser("init", help="set up the current project")
    init.add_argument(
        "--claude-hook",
        action="store_true",
        help="also remind Claude Code to check for a branch on every message",
    )
    init.set_defaults(run=_init)
    ui = commands.add_parser("ui", help="open the overview of your projects, or one map")
    ui.add_argument("path", nargs="?", help="a project folder to open (default: all projects)")
    ui.set_defaults(run=_ui)
    hook = commands.add_parser("hook", help="print the reminder used by the Claude Code hook")
    hook.set_defaults(run=_hook)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except TangentError as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
