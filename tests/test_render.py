from dataclasses import replace

from tangent_mcp.models import Branch, Note
from tangent_mcp.render import (
    branch_line,
    detail_text,
    footer,
    matches_text,
    others_text,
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
