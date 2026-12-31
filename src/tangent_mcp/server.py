"""The MCP server: seven tools over the project's store."""

import warnings
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from mcp.server import MCPServer
from mcp.server.mcpserver import Context, ListRoots, Resolve
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ListRootsResult

from .models import Branch, TangentError
from .project import open_store, resolve_project
from .render import branch_line, detail_text, footer, matches_text, status_text
from .rules import SERVER_INSTRUCTIONS
from .store import Store


def details(store: Store, branch: Branch) -> str:
    parent = store.get_branch(branch.parent_id) if branch.parent_id else None
    return detail_text(branch, parent, store.children(branch.id), store.notes(branch.id))


def build_server(env: Mapping[str, str], cwd: Path, home: Path) -> MCPServer:
    """One server process is one agent session."""
    server = MCPServer("tangent", instructions=SERVER_INSTRUCTIONS, log_level="WARNING")
    session_id = uuid4().hex
    project: Path | None = None

    async def workspace_roots(ctx: Context) -> ListRootsResult | ListRoots:
        # Asking a client that doesn't support roots fails the whole tool call.
        capabilities = ctx.client_capabilities
        supported = capabilities is not None and capabilities.roots is not None
        if supported and project is None and not env.get("TANGENT_PROJECT"):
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

    def run(ctx: Context, roots: ListRootsResult, action: Callable[[Store], str]) -> str:
        nonlocal project
        client = ctx.session.client_params
        agent = client.client_info.name if client else "unknown"
        try:
            if project is None:
                uris = [str(root.uri) for root in roots.roots]
                project = resolve_project(env, uris, cwd, home)
            store = open_store(project)
            store.ensure_session(session_id, agent)
            text = action(store)
            return f"{text}\n\n{footer(store.current_branch(session_id))}"
        except TangentError as e:
            raise ToolError(str(e)) from e

    @server.tool(structured_output=False)
    def tangent_status(ctx: Context, roots: Roots) -> str:
        """Show the current branch and the project's open and parked branches."""
        return run(ctx, roots, lambda s: status_text(s.current_branch(session_id), s.unfinished()))

    @server.tool(structured_output=False)
    def start_branch(
        ctx: Context, roots: Roots, title: str, short_summary: str, parent_id: str | None = None
    ) -> str:
        """Start a branch and make it current. It goes under the current branch unless parent_id is given."""
        return run(
            ctx, roots,
            lambda s: "Started " + branch_line(
                s.start_branch(session_id, title, short_summary, parent_id)
            ),
        )

    @server.tool(structured_output=False)
    def switch_branch(ctx: Context, roots: Roots, branch_id: str) -> str:
        """Return to an existing branch and show what it recorded. Reopens it if it was closed."""
        return run(
            ctx, roots,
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
    ) -> str:
        """Save a branch's summary and conclusion and close it. Defaults to the current branch, then moves to its parent."""
        return run(
            ctx, roots,
            lambda s: "Closed " + branch_line(
                s.close_branch(session_id, summary, conclusion, status, branch_id)
            ),
        )

    @server.tool(structured_output=False)
    def add_note(ctx: Context, roots: Roots, text: str, branch_id: str | None = None) -> str:
        """Add a finding, or an option not explored, to the current branch or to branch_id."""
        return run(
            ctx, roots,
            lambda s: f"Noted on {s.add_note(session_id, text, branch_id).branch_id}.",
        )

    @server.tool(structured_output=False)
    def get_branch(ctx: Context, roots: Roots, branch_id: str) -> str:
        """Show everything recorded about a branch."""
        return run(ctx, roots, lambda s: details(s, s.get_branch(branch_id)))

    @server.tool(structured_output=False)
    def find_branches(ctx: Context, roots: Roots, query: str) -> str:
        """Search all branches, including concluded ones, by title, summary and notes."""
        return run(ctx, roots, lambda s: matches_text(query, s.find(query)))

    return server
