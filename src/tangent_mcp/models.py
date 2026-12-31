from dataclasses import dataclass
from typing import Literal

Status = Literal["open", "concluded", "parked", "untried"]
Kind = Literal["topic", "question"]


class TangentError(Exception):
    """A problem whose message is safe to show to an agent or the user."""


@dataclass(frozen=True)
class Branch:
    id: str
    parent_id: str | None
    title: str
    short_summary: str
    summary: str
    conclusion: str
    status: Status
    created_at: str
    updated_at: str
    created_by_agent: str
    created_in_session: str
    kind: Kind = "topic"  # a question holds the options offered as its children


@dataclass(frozen=True)
class Note:
    id: int
    branch_id: str
    text: str
    created_at: str
    agent: str
    session: str


@dataclass(frozen=True)
class Session:
    id: str
    agent: str
    started_at: str
    last_seen_at: str
    current_branch_id: str
