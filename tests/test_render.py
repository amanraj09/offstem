from dataclasses import replace

from tangent_mcp.models import Branch, Note
from tangent_mcp.render import (
    back_line,
    branch_line,
    detail_text,
    footer,
    matches_text,
    others_text,
    questions_text,
    status_text,
)

b7 = Branch(
    id="b7", parent_id="b2", title="Caching", short_summary="Redis or in-memory",
    summary="", conclusion="", status="parked",
    created_at="2026-12-18T10:00:00.000000+00:00",
    updated_at="2026-12-18T11:00:00.000000+00:00",
    created_by_agent="cursor", created_in_session="s1",
)


def test_branch_line():
    assert branch_line(b7) == "b7 [parked] Caching — Redis or in-memory"


def test_branch_line_without_summary():
    assert branch_line(replace(b7, short_summary="")) == "b7 [parked] Caching"


def test_footer():
    assert footer("repo", b7) == 'Tangent · repo · current: "Caching" (b7, parked)'


def test_others_text():
    assert others_text([]) == ""
    assert others_text(["web", "api"]) == (
        "Other projects (pass project to record there): web, api"
    )


def test_long_short_summary_is_cut():
    line = branch_line(replace(b7, short_summary="x" * 500))
    assert len(line) <= 200 and line.endswith("…")


def test_status_caps_list():
    branches = [replace(b7, id=f"b{n}") for n in range(1, 26)]
    lines = status_text(b7, branches).splitlines()
    assert sum(line.startswith("b") for line in lines) == 20
    assert "b20 [parked]" in "\n".join(lines) and "b21 " not in "\n".join(lines)
    assert lines[-1] == "5 more; use find_branches."


def test_status_within_cap_mentions_no_more():
    text = status_text(b7, [b7])
    assert "b7 [parked] Caching" in text and "more;" not in text


def test_status_empty():
    assert "No open or parked branches." in status_text(b7, [])


def test_detail_shows_everything():
    branch = replace(b7, summary="Compared both.", conclusion="Use Redis.")
    text = detail_text(
        branch,
        replace(b7, id="b2", title="Performance", status="open"),
        [replace(b7, id="b8", title="Eviction")],
        [Note(1, "b7", "TTL matters", "2026-12-18T10:30:00+00:00", "cursor", "s1")],
    )
    for part in ("b7 [parked] Caching", "b2 [open] Performance", "b8 [parked] Eviction",
                 "Compared both.", "Use Redis.", "TTL matters", "cursor", "2026-12-18"):
        assert part in text


def test_detail_omits_empty_fields():
    text = detail_text(b7, None, [], [])
    for label in ("Summary", "Conclusion", "Parent", "Children", "Notes"):
        assert label not in text


def test_matches():
    assert "b7 [parked] Caching" in matches_text("cache", [b7])


def test_no_matches():
    text = matches_text("kafka", [])
    assert "No branches match" in text and "kafka" in text


def titled(title, status="open", **kw):
    return replace(b7, title=title, status=status, **kw)


def test_question_line():
    assert branch_line(titled("Which database?", kind="question", short_summary="")) == (
        "b7 [open] question: Which database?"
    )


def test_footer_path():
    path = [titled("Storage"), titled("Which database?", kind="question")]
    assert footer("repo", titled("SQLite"), path) == (
        'Tangent · repo · current: "SQLite" (b7, open) · path: Storage › Which database?'
    )
    assert footer("repo", titled("SQLite"), []) == 'Tangent · repo · current: "SQLite" (b7, open)'


def test_footer_path_cut():
    path = [titled(f"Level {i} " + "x" * 60) for i in range(6)]
    text = footer("repo", titled("Here"), path)
    assert len(text) <= 300 and "Level 0" in text and "Level 1" not in text and "Level 5" in text
    assert " › … › " in text and "x" * 40 not in text


def test_back_line():
    q = titled("Which database?", kind="question")
    options = [titled("SQLite", "concluded"), titled("Postgres", "untried"), titled("Plain files", "untried")]
    assert back_line(q, options) == (
        'Back at question b7 "Which database?". Tried: SQLite (concluded).'
        " Untried: Postgres, Plain files."
    )
    assert back_line(q, options[1:]) == 'Back at question b7 "Which database?". Untried: Postgres, Plain files.'


def test_questions_text():
    q = titled("Which database?", "parked", kind="question")
    assert questions_text([(q, [titled("Postgres", "untried")])]) == (
        "Questions with untried options:\nb7 [parked] Which database? — untried: Postgres"
    )
    assert questions_text([]) == ""
