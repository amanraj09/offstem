"""Branches → what the map draws. No Streamlit here."""

import string
from dataclasses import dataclass

from ..models import Branch
from ..render import cut

COLORS = {"open": "#2563eb", "concluded": "#16a34a", "parked": "#d97706"}
TEXT_LENGTH = 80


@dataclass(frozen=True)
class MapNode:
    id: str
    parent_id: str | None
    label: str
    color: str
    is_current: bool
    depth: int


_ESCAPES = str.maketrans({c: f"&#{ord(c)};" for c in string.punctuation})


def plain(text: str) -> str:
    """Escape text for a markdown label, so nothing an agent wrote is rendered
    as formatting, HTML, or an image that would be fetched from the network."""
    return text.translate(_ESCAPES)


def _label(b: Branch) -> str:
    parts = [f"**{plain(cut(b.title, TEXT_LENGTH))}**"]
    if b.short_summary:
        parts.append(plain(cut(b.short_summary, TEXT_LENGTH)))
    parts.append(f"*{b.status}*")
    return "\n\n".join(parts)


def _children(branches: list[Branch]) -> dict[str | None, list[Branch]]:
    children: dict[str | None, list[Branch]] = {}
    for b in sorted(branches, key=lambda b: int(b.id[1:])):
        children.setdefault(b.parent_id, []).append(b)
    return children


def build_nodes(branches: list[Branch], active_id: str) -> list[MapNode]:
    children = _children(branches)
    nodes = []
    todo = [(b, 0) for b in reversed(children.get(None, []))]
    while todo:
        b, depth = todo.pop()
        nodes.append(
            MapNode(b.id, b.parent_id, _label(b), COLORS[b.status], b.id == active_id, depth)
        )
        todo += [(child, depth + 1) for child in reversed(children.get(b.id, []))]
    return nodes


def changed_fields(opened: Branch, edited: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in edited.items() if value != getattr(opened, name)}


def subtree_size(branches: list[Branch], branch_id: str) -> int:
    children = _children(branches)
    size, todo = 0, [branch_id]
    while todo:
        size += 1
        todo += [child.id for child in children.get(todo.pop(), [])]
    return size
