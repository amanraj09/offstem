"""The MCP server: eight tools over the stores of the user's projects."""

import sqlite3
import warnings
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server import MCPServer
from mcp.server.mcpserver import Context, ListRoots, Resolve
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ListRootsResult

from .models import Branch, OffstemError
from .project import chosen_folder, open_store, peek_store, resolve_project
from .registry import is_usable, load, names, register
from .render import (
    branch_line,
    detail_text,
    back_line,
    footer,
    matches_text,
    others_text,
    questions_text,
    status_text,
)
from .rules import SERVER_INSTRUCTIONS
from .store import Store

OTHER_PROJECTS = 10


def details(store: Store, branch: Branch) -> str:
    parent = store.get_branch(branch.parent_id) if branch.parent_id else None
    return detail_text(branch, parent, store.children(branch.id), store.notes(branch.id))


def build_server(env: Mapping[str, str], cwd: Path, home: Path) -> MCPServer:
    """One server process is one agent session."""
    server = MCPServer("offstem", instructions=SERVER_INSTRUCTIONS, log_level="WARNING")
    session_id = uuid4().hex
    own: Path | None = None  # the chat's own project, found from its folder
    active: Path | None = None  # where calls without `project` go

    async def workspace_roots(ctx: Context) -> ListRootsResult | ListRoots:
        # Asking a client that doesn't support roots fails the whole tool call.
        capabilities = ctx.client_capabilities
        supported = capabilities is not None and capabilities.roots is not None
        if supported and own is None and not chosen_folder(env):
            if not ctx.session.can_send_request:
                return ListRoots()  # 2026 protocol: the SDK asks as part of this call
            # Older protocol: ask directly, so that a client that answers with an
            # error or an odd address costs us the hint, not every tool.
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    return await ctx.session.list_roots()
            except Exception:
                pass
        return ListRootsResult(roots=[])

    Roots = Annotated[ListRootsResult, Resolve(workspace_roots)]

    def known() -> dict[str, Path]:
        return names([folder for folder in load(home) if is_usable(folder)])

    def name_of(folder: Path) -> str:
        return next((n for n, f in known().items() if f == folder), folder.name)

    def choose(roots: ListRootsResult, name: str | None) -> Path:
        nonlocal own, active
        if name is not None:
            projects = known()
            if name not in projects:
                listed = ", ".join(projects) or "none"
                raise OffstemError(f'No set-up project is named "{name}". Known: {listed}.')
            active = projects[name]
        if active is None:
            if own is None:
                uris = [str(root.uri) for root in roots.roots]
                own = resolve_project(env, uris, cwd, home).resolve()
            active = own
        return active

    def run(
        ctx: Context, roots: ListRootsResult, name: str | None, action: Callable[[Store], str]
    ) -> str:
        client = ctx.session.client_params
        agent = client.client_info.name if client else "unknown"
        folder: Path | None = None
        try:
            folder = choose(roots, name)
            store = open_store(folder)
            register(home, folder)
            store.ensure_session(session_id, agent)
            text = action(store)
            current = store.current_branch(session_id)
            ending = footer(name_of(folder), current, store.path(current.id))
            return f"{text}\n\n{ending}"
        except OffstemError as e:
            raise ToolError(str(e)) from e
        except sqlite3.Error as e:
            raise ToolError(f"Offstem couldn't use its database in {folder}: {e}") from e

    def status(store: Store) -> str:
        text = status_text(store.current_branch(session_id), store.unfinished())
        text = "\n\n".join(p for p in (text, questions_text(store.unfinished_questions())) if p)
        others = []
        for n, f in known().items():
            if f != active:
                try:
                    others.append((peek_store(f).last_activity(), n))
                except sqlite3.Error:
                    pass  # unreadable: not offered

        recent = [n for _, n in sorted(others, reverse=True)[:OTHER_PROJECTS]]
        return "\n\n".join(part for part in (text, others_text(recent)) if part)

    Project = str | None

    @server.tool(structured_output=False)
    def offstem_status(ctx: Context, roots: Roots, project: Project = None) -> str:
        """Show the current branch and the project's open and parked branches."""
        return run(ctx, roots, project, status)

    @server.tool(structured_output=False)
    def start_branch(
        ctx: Context,
        roots: Roots,
        title: str,
        short_summary: str,
        parent_id: str | None = None,
        project: Project = None,
    ) -> str:
        """Start a branch and make it current. It goes under the current branch unless parent_id is given."""
        return run(
            ctx, roots, project,
            lambda s: "Started " + branch_line(
                s.start_branch(session_id, title, short_summary, parent_id)
            ),
        )

    @server.tool(structured_output=False)
    def switch_branch(
        ctx: Context, roots: Roots, branch_id: str, project: Project = None
    ) -> str:
        """Return to an existing branch and show what it recorded. Reopens it if it was closed."""
        return run(
            ctx, roots, project,
            lambda s: "Switched to " + details(s, s.switch_branch(session_id, branch_id)),
        )

    @server.tool(structured_output=False)
    def close_branch(
        ctx: Context,
        roots: Roots,
        summary: str,
        conclusion: str,
        status: Literal["concluded", "parked"],
        branch_id: str | None = None,
        project: Project = None,
    ) -> str:
        """Save a branch's summary and conclusion and close it. Defaults to the current branch, then moves to its parent."""
        def close(s: Store) -> str:
            was = s.current_branch(session_id)
            closed = s.close_branch(session_id, summary, conclusion, status, branch_id)
            text = "Closed " + branch_line(closed)
            now = s.current_branch(session_id)
            if was.id == closed.id and now.kind == "question":
                text += "\n" + back_line(now, s.children(now.id))
            return text

        return run(ctx, roots, project, close)

    @server.tool(structured_output=False)
    def offer_options(
        ctx: Context,
        roots: Roots,
        question: str,
        options: list[str],
        parent_id: str | None = None,
        project: Project = None,
    ) -> str:
        """Record a question you asked the user and the options you offered, before they choose. Options start untried."""
        def offer(s: Store) -> str:
            asked, offered = s.offer_options(session_id, question, options, parent_id)
            return "\n".join([f"Recorded {branch_line(asked)}", *(branch_line(o) for o in offered)])

        return run(ctx, roots, project, offer)

    @server.tool(structured_output=False)
    def add_note(
        ctx: Context,
        roots: Roots,
        text: str,
        branch_id: str | None = None,
        project: Project = None,
    ) -> str:
        """Add a finding, or an option not explored, to the current branch or to branch_id."""
        return run(
            ctx, roots, project,
            lambda s: f"Noted on {s.add_note(session_id, text, branch_id).branch_id}.",
        )

    @server.tool(structured_output=False)
    def get_branch(
        ctx: Context, roots: Roots, branch_id: str, project: Project = None
    ) -> str:
        """Show everything recorded about a branch."""
        return run(ctx, roots, project, lambda s: details(s, s.get_branch(branch_id)))

    @server.tool(structured_output=False)
    def find_branches(
        ctx: Context, roots: Roots, query: str, project: Project = None
    ) -> str:
        """Search all branches, including concluded ones, by title, summary and notes."""
        return run(ctx, roots, project, lambda s: matches_text(query, s.find(query)))

    return server
