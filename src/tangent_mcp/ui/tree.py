"""Branches → what the map draws. No Streamlit here."""

import string
from dataclasses import dataclass

from ..models import Branch
from ..render import cut

STATUS_STYLE: dict[str, tuple[str, str]] = {
    "open": ("○", "#2563eb"),
    "parked": ("⏸\ufe0e", "#d97706"),  # \ufe0e: a plain symbol, not an emoji
    "concluded": ("✓", "#16a34a"),
}
TEXT_LENGTH = 80


@dataclass(frozen=True)
class MapNode:
    id: str
    parent_id: str | None
    label: str
    color: str
    is_current: bool
    depth: int
    dimmed: bool  # shown only as context for a match below it


_ESCAPES = str.maketrans({c: f"&#{ord(c)};" for c in string.punctuation})


def plain(text: str) -> str:
    """Escape text for a markdown label, so nothing an agent wrote is rendered
    as formatting, HTML, or an image that would be fetched from the network."""
    return text.translate(_ESCAPES)


def badge_text(status: str) -> str:
    return f"{STATUS_STYLE[status][0]} {status}"


def counts(branches: list[Branch]) -> dict[str, int]:
    totals = dict.fromkeys(STATUS_STYLE, 0)
    for b in branches:
        if b.parent_id is not None:
            totals[b.status] += 1
    return totals


def _label(b: Branch, is_current: bool) -> str:
    parts = [f"**{plain(cut(b.title, TEXT_LENGTH))}**"]
    if b.short_summary:
        parts.append(plain(cut(b.short_summary, TEXT_LENGTH)))
    parts.append(badge_text(b.status))
    if is_current:
        parts.append("📍 you are here")
    return "\n\n".join(parts)


def _children(branches: list[Branch]) -> dict[str | None, list[Branch]]:
    children: dict[str | None, list[Branch]] = {}
    for b in sorted(branches, key=lambda b: int(b.id[1:])):
        children.setdefault(b.parent_id, []).append(b)
    return children


def matching(
    branches: list[Branch], status: str | None, query: str
) -> tuple[set[str], set[str]]:
    words = query.casefold().split()
    parents = {b.id: b.parent_id for b in branches}
    matches = {
        b.id
        for b in branches
        if b.parent_id is not None
        and (status is None or b.status == status)
        and all(w in f"{b.title} {b.short_summary}".casefold() for w in words)
    }
    context: set[str] = set()
    for branch_id in matches:
        parent = parents.get(branch_id)
        while parent is not None and parents.get(parent) is not None:
            if parent in matches or parent in context:
                break
            context.add(parent)
            parent = parents.get(parent)
    return matches, context


def build_nodes(
    branches: list[Branch], active_id: str, status: str | None = None, query: str = ""
) -> list[MapNode]:
    """Cards for the tree, depth-first. The project root is the page header, not a card."""
    matches, context = matching(branches, status, query)
    shown = matches | context
    children = _children(branches)
    todo = [(b, 0) for root in reversed(children.get(None, [])) for b in reversed(children.get(root.id, []))]
    nodes = []
    while todo:
        b, depth = todo.pop()
        if b.id not in shown:
            continue
        is_current = b.id == active_id
        nodes.append(
            MapNode(
                b.id,
                None if depth == 0 else b.parent_id,
                _label(b, is_current),
                STATUS_STYLE[b.status][1],
                is_current,
                depth,
                b.id in context,
            )
        )
        todo += [(child, depth + 1) for child in reversed(children.get(b.id, []))]
    return nodes


def is_new_click(returned: int, sent: int, seen: int | None) -> bool:
    """Whether the map's returned timestamp is a click not yet handled.

    The map keeps returning its last click until it is clicked again, even after
    the page sends it a rebuilt map, so a click is new only once.
    """
    return returned != sent and returned != seen


def changed_fields(opened: Branch, edited: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in edited.items() if value != getattr(opened, name)}


def subtree_size(branches: list[Branch], branch_id: str) -> int:
    children = _children(branches)
    size, todo = 0, [branch_id]
    while todo:
        size += 1
        todo += [child.id for child in children.get(todo.pop(), [])]
    return size
