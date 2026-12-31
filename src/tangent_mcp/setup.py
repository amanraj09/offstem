"""What `tangent init` writes into a project."""

import json
from pathlib import Path

from .models import TangentError
from .registry import register
from .project import create_data_dir, project_repo
from .rules import BRANCH_RULES, HOOK_LINE
from .source import SOURCE

START = "<!-- tangent:start -->"
END = "<!-- tangent:end -->"
BLOCK = f"""{START}
## Tangent

{BRANCH_RULES}

At the start of a session, call tangent_status before any other Tangent tool.
{END}"""
CURSOR_FRONTMATTER = """---
description: Record discussion branches with Tangent
alwaysApply: true
---
"""
# Runs on every message, so it needs neither Python nor the network.
HOOK_COMMAND = f"echo '{HOOK_LINE}'"
HOOK_PREFIX = "echo 'Tangent: "
CLAUDE_SETTINGS = ".claude/settings.local.json"

CONFIG_SNIPPETS = f"""\
Connect your agent (once; it then works in every project):

Claude Code
  claude mcp add --scope user tangent -- uvx --from {SOURCE} tangent serve

Cursor (~/.cursor/mcp.json) and Windsurf (~/.codeium/windsurf/mcp_config.json)
  {{"mcpServers": {{"tangent": {{"command": "uvx",
    "args": ["--from", "{SOURCE}", "tangent", "serve"]}}}}}}

Codex (~/.codex/config.toml)
  [mcp_servers.tangent]
  command = "uvx"
  args = ["--from", "{SOURCE}", "tangent", "serve"]

If an agent records to the wrong folder, set TANGENT_PROJECT to your project's
folder in that agent's MCP config."""


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")  # bytes keep the file's line endings
    except FileNotFoundError:
        return ""
    except UnicodeDecodeError as e:
        raise TangentError(f"{path} isn't a UTF-8 text file. Nothing was changed.") from e


def _with_newline(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"


def _with_block(path: Path, text: str) -> str:
    starts, ends = text.count(START), text.count(END)
    if (starts, ends) == (0, 0):
        separator = "\n" if text.strip() else ""
        return f"{_with_newline(text)}{separator}{BLOCK}\n"
    start, end = text.find(START), text.find(END)
    if (starts, ends) != (1, 1) or end < start:
        raise TangentError(
            f"{path} has damaged Tangent markers. Remove the {START} and {END} lines"
            " and what Tangent wrote between them, then run this again."
            " Nothing was changed."
        )
    return text[:start] + BLOCK + text[end + len(END):]


def _with_hook(path: Path, text: str) -> str:
    problem = TangentError(
        f"{path} isn't in the format Claude Code uses. Fix it, then run this again."
        " Nothing was changed."
    )
    try:
        settings = json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as e:
        raise problem from e
    if not isinstance(settings, dict):
        raise problem
    hooks = settings.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise problem
    groups = hooks.setdefault("UserPromptSubmit", [])
    if not isinstance(groups, list):
        raise problem
    ours = [
        hook
        for group in groups
        if isinstance(group, dict) and isinstance(group.get("hooks"), list)
        for hook in group["hooks"]
        if isinstance(hook, dict) and str(hook.get("command")).startswith(HOOK_PREFIX)
    ]
    if any(hook["command"] == HOOK_COMMAND for hook in ours):
        return text
    if ours:
        ours[0]["command"] = HOOK_COMMAND
    else:
        groups.append({"hooks": [{"type": "command", "command": HOOK_COMMAND}]})
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def init_project(
    folder: Path, claude_hook: bool = False, home: Path | None = None
) -> list[str]:
    repo = project_repo(folder, home or Path.home())
    project = repo or folder

    # Work out every change first, so a refusal leaves the project untouched.
    changes: dict[Path, str] = {}
    for name in ("AGENTS.md", "CLAUDE.md"):
        path = project / name
        if path.exists():
            changes[path] = _with_block(path, _read(path))
    if (project / ".cursor").is_dir():
        path = project / ".cursor/rules/tangent.mdc"
        changes[path] = _with_block(path, _read(path) or CURSOR_FRONTMATTER)
    if not changes:
        path = project / "AGENTS.md"
        changes[path] = _with_block(path, "")

    ignored = [".tangent/"]
    if claude_hook:
        path = project / CLAUDE_SETTINGS
        changes[path] = _with_hook(path, _read(path))
        ignored.append(CLAUDE_SETTINGS)
    if repo:
        path = project / ".gitignore"
        text = _read(path)
        present = {line.strip() for line in text.splitlines()}
        missing = [line for line in ignored if line not in present]
        if missing:
            text = _with_newline(text) + "".join(f"{line}\n" for line in missing)
        changes[path] = text

    create_data_dir(project)
    register(home or Path.home(), project)
    done = [f"Tangent is set up for {project}"]
    for path, text in changes.items():
        name = path.relative_to(project)
        if path.exists() and _read(path) == text:
            done.append(f"  {name} is already up to date")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        done.append(f"  updated {name}")
    return done
