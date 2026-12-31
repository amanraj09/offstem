"""Branches as the compact text agents read."""

from .models import Branch, Note

LINE_LENGTH = 200
TITLE_LENGTH = 80
PATH_TITLE_LENGTH = 40
PATH_KEEP = 4  # with more ancestors, show the first, "…", and the last few
FOOTER_LENGTH = 300


def cut(text: str, length: int) -> str:
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def branch_line(b: Branch) -> str:
    kind = "question: " if b.kind == "question" else ""
    line = f"{b.id} [{b.status}] {kind}{b.title}"
    if b.short_summary:
        line += f" — {b.short_summary}"
    return cut(line, LINE_LENGTH)


def footer(project: str, current: Branch, path: list[Branch] = ()) -> str:
    title = cut(current.title, TITLE_LENGTH)
    text = f'Tangent · {project} · current: "{title}" ({current.id}, {current.status})'
    titles = [cut(b.title, PATH_TITLE_LENGTH) for b in path]
    if len(titles) > PATH_KEEP:
        titles = [titles[0], "…", *titles[-(PATH_KEEP - 1):]]
    while titles:
        joined = f"{text} · path: {' › '.join(titles)}"
        if len(joined) <= FOOTER_LENGTH or len(titles) <= 2:
            return cut(joined, FOOTER_LENGTH)
        titles = [titles[0], "…", *titles[3:]] if titles[1] == "…" else [titles[0], "…", *titles[2:]]
    return text


def back_line(question: Branch, options: list[Branch]) -> str:
    tried = [f"{o.title} ({o.status})" for o in options if o.status != "untried"]
    untried = [o.title for o in options if o.status == "untried"]
    parts = [f'Back at question {question.id} "{question.title}".']
    if tried:
        parts.append(f"Tried: {', '.join(tried)}.")
    if untried:
        parts.append(f"Untried: {', '.join(untried)}.")
    return " ".join(parts)


def questions_text(pairs: list[tuple[Branch, list[Branch]]]) -> str:
    if not pairs:
        return ""
    lines = ["Questions with untried options:"]
    for question, untried in pairs:
        line = f"{question.id} [{question.status}] {question.title} — untried: "
        lines.append(cut(line + ", ".join(o.title for o in untried), LINE_LENGTH))
    return "\n".join(lines)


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
