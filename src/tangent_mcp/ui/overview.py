"""What the overview page shows about each project. No Streamlit here."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from tangent_mcp.models import Branch
from tangent_mcp.project import peek_store
from tangent_mcp.registry import is_usable, load, names
from tangent_mcp.ui.tree import counts

RECENT = 3


@dataclass(frozen=True)
class ProjectCard:
    name: str
    folder: Path
    usable: bool  # False: its folder or database is gone, or can't be read
    error: str = ""  # why it can't be read
    last_activity: str = ""
    current: Branch | None = None
    totals: dict[str, int] | None = None
    recent_open: tuple[Branch, ...] = ()


def ago(timestamp: str, now: datetime) -> str:
    if not timestamp:
        return "never"
    then = datetime.fromisoformat(timestamp)
    seconds = (now - then).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    days = (now.date() - then.date()).days
    if days == 0:
        return f"{int(seconds // 3600)} h ago"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    return then.date().isoformat()


def _card(name: str, folder: Path) -> ProjectCard:
    if not is_usable(folder):
        return ProjectCard(name, folder, usable=False)
    store = peek_store(folder)
    try:
        branches = store.all_branches()
        last_activity = store.last_activity()
        current = store.get_branch(store.active_branch_id())
    except sqlite3.Error as e:
        return ProjectCard(name, folder, usable=False, error=str(e))
    open_ones = sorted((b for b in branches if b.status == "open" and b.parent_id),
                       key=lambda b: b.updated_at, reverse=True)
    return ProjectCard(
        name, folder, True,
        last_activity=last_activity,
        current=current,
        totals=counts(branches),
        recent_open=tuple(open_ones[:RECENT]),
    )


def project_cards(home: Path) -> list[ProjectCard]:
    """Every listed project, most recently discussed first; missing ones last."""
    cards = [_card(name, folder) for name, folder in names(load(home)).items()]
    return sorted(cards, key=lambda c: (c.usable, c.last_activity), reverse=True)
