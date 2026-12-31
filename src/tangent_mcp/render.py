"""Branches as the compact text agents read."""

from .models import Branch, Note

LINE_LENGTH = 200
TITLE_LENGTH = 80


def cut(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def branch_line(b: Branch) -> str:
    line = f"{b.id} [{b.status}] {b.title}"
    if b.short_summary:
        line += f" — {b.short_summary}"
    return cut(line, LINE_LENGTH)


def footer(project: str, current: Branch) -> str:
    title = cut(current.title, TITLE_LENGTH)
    return f'Tangent · {project} · current: "{title}" ({current.id}, {current.status})'


def others_text(names: list[str]) -> str:
    if not names:
        return ""
    return "Other projects (pass project to record there): " + ", ".join(names)


def status_text(current: Branch, unfinished: list[Branch], cap: int = 20) -> str:
    if not unfinished:
        return "No open or parked branches."
    lines = ["Open and parked branches, most recent first:"]
    lines += [branch_line(b) for b in unfinished[:cap]]
    if len(unfinished) > cap:
        lines.append(f"{len(unfinished) - cap} more; use find_branches.")
    return "\n".join(lines)


def detail_text(
    b: Branch, parent: Branch | None, children: list[Branch], notes: list[Note]
) -> str:
    lines = [branch_line(b), f"Started {b.created_at[:10]} by {b.created_by_agent}"]
    if parent:
        lines.append(f"Parent: {branch_line(parent)}")
    if b.summary:
        lines.append(f"Summary: {b.summary}")
    if b.conclusion:
        lines.append(f"Conclusion: {b.conclusion}")
    if children:
        lines += ["Children:", *(f"- {branch_line(c)}" for c in children)]
    if notes:
        lines += ["Notes:", *(f"- {n.text}" for n in notes)]
    return "\n".join(lines)


def matches_text(query: str, matches: list[Branch]) -> str:
    if not matches:
        return f'No branches match "{query}".'
    return "\n".join(branch_line(b) for b in matches)
