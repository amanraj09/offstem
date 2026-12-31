import html
import sys
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

import tangent_mcp.ui
from tangent_mcp.models import Branch
from tangent_mcp.project import open_store
from tangent_mcp.ui.tree import (
    badge_text,
    build_nodes,
    changed_fields,
    counts,
    is_new_click,
    matching,
    subtree_size,
)

APP = str(Path(tangent_mcp.ui.__file__).parent / "app.py")


def make(id, parent, title="T", **fields):
    base = Branch(id, parent, title, "", "", "", "open", "", "", "cursor", "s1")
    return replace(base, **fields)


TREE = [
    make("b0", None, "repo"),
    make("b1", "b0", "A"),
    make("b2", "b0", "B"),
    make("b3", "b1", "A1", status="parked"),
    make("b10", "b1", "A2"),
]


def test_nodes_are_depth_first_with_depth():
    nodes = build_nodes(TREE, "b3")
    assert [(n.id, n.depth) for n in nodes] == [("b1", 0), ("b3", 1), ("b10", 1), ("b2", 0)]


def test_root_is_not_a_card():
    nodes = build_nodes(TREE, "b3")
    assert "b0" not in {n.id for n in nodes}
    assert [(n.id, n.parent_id, n.depth) for n in nodes][:2] == [("b1", None, 0), ("b3", "b1", 1)]


def test_very_deep_trees_work():
    chain = [make("b0", None)] + [make(f"b{i}", f"b{i - 1}") for i in range(1, 3000)]
    assert build_nodes(chain, "b0")[-1].depth == 2998


def test_current_is_marked_once():
    assert [n.id for n in build_nodes(TREE, "b3") if n.is_current] == ["b3"]


def test_current_card_says_you_are_here():
    labels = {n.id: n.label for n in build_nodes(TREE, "b3")}
    assert "you are here" in labels["b3"] and "you are here" not in labels["b1"]


def test_label_has_status_and_escapes_html():
    tree = [make("b0", None), make("b1", "b0", "<b>x</b>", short_summary="y" * 300, status="parked")]
    label = build_nodes(tree, "b0")[0].label
    assert "<b>x</b>" not in label and "⏸\ufe0e parked" in label and "y" * 81 not in label


def test_status_colors_differ():
    branches = [make("b0", None), make("b1", "b0"), make("b2", "b0", status="parked"),
                make("b3", "b0", status="concluded")]
    assert [n.color for n in build_nodes(branches, "b0")] == ["#2563eb", "#d97706", "#16a34a"]


def test_badge_text():
    assert [badge_text(s) for s in ("open", "parked", "concluded")] == [
        "○ open", "⏸\ufe0e parked", "✓ concluded",
    ]


def test_counts_exclude_root():
    assert counts(TREE) == {"open": 3, "parked": 1, "concluded": 0, "untried": 0}


def test_filter_by_status_keeps_ancestors_as_context():
    assert matching(TREE, "parked", "") == ({"b3"}, {"b1"})
    nodes = build_nodes(TREE, "b0", status="parked")
    assert [(n.id, n.dimmed) for n in nodes] == [("b1", True), ("b3", False)]


def test_no_filter_matches_everything():
    assert matching(TREE, None, " ") == ({"b1", "b2", "b3", "b10"}, set())


def test_search_is_case_insensitive_and_needs_every_word():
    tree = [make("b0", None), make("b1", "b0", "Cache layer", short_summary="Redis or memory")]
    assert matching(tree, None, "redis CACHE")[0] == {"b1"}
    assert matching(tree, None, "redis kafka")[0] == set()


def test_click_counts_once():
    # The map returns what was sent (no click), then a click, then the same click
    # again after the page sends a rebuilt map.
    assert not is_new_click(returned=5, sent=5, seen=None)
    assert is_new_click(returned=9, sent=5, seen=None)
    assert not is_new_click(returned=9, sent=12, seen=9)
    assert is_new_click(returned=20, sent=12, seen=9)


def test_changed_fields_only():
    opened = make("b1", "b0", "A", summary="s")
    edited = {"title": "New", "summary": "s", "status": "open"}
    assert changed_fields(opened, edited) == {"title": "New"}


def test_subtree_size():
    assert subtree_size(TREE, "b1") == 3 and subtree_size(TREE, "b2") == 1


# --- the page, in List view (AppTest can't render the map component) ---


@pytest.fixture
def store(tmp_path):
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    s = open_store(folder)
    s.ensure_session("s1", "cursor")
    s.start_branch("s1", "Storage", "Where data lives")
    s.start_branch("s1", "Option SQLite", "One file")
    s.add_note("s1", "WAL handles several writers")
    s.close_branch("s1", "Compared.", "Chose SQLite.", "concluded")
    s.folder = folder
    return s


@pytest.fixture
def page(store, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.py", str(store.folder)])
    at = AppTest.from_file(APP, default_timeout=20)
    at.session_state["view"] = "List"
    return ok(at.run())


def ok(at):
    assert not at.exception, at.exception
    return at


def shown(at):
    kinds = (at.markdown, at.caption, at.text, at.warning, at.info, at.success, at.error,
             at.subheader)
    # Escaped agent text (e.g. "&#46;") shows as plain characters in the browser.
    return html.unescape("\n".join(str(e.value) for kind in kinds for e in kind))


def button(at, label):
    return next(b for b in at.button if label in html.unescape(b.label))


def row(at, title):
    return next(b for b in at.button
                if (b.key or "").startswith("list-") and title in html.unescape(b.label))


def field(at, label):
    return next(w for w in [*at.text_input, *at.text_area, *at.selectbox] if w.label == label)


def has_field(at, label):
    return any(w.label == label for w in [*at.text_input, *at.text_area, *at.selectbox])


def open_branch(at, title):
    return ok(row(at, title).click().run())


def edit(at):
    return ok(button(at, "Edit").click().run())


def test_summary_bar_counts_and_now(page):
    text = shown(page)
    assert "1 open" in text and "1 concluded" in text and "0 parked" in text
    assert button(page, "Now:").label == "📍 Now: Storage"


def test_list_marks_current_and_status(page):
    assert "📍" in row(page, "Storage").label and "○ open" in row(page, "Storage").label
    assert "✓ concluded" in row(page, "Option SQLite").label
    assert not [b for b in page.button if (b.key or "") == "list-b0"]


def test_reading_view_is_read_only_until_edit(page):
    open_branch(page, "Option SQLite")
    assert not has_field(page, "Conclusion") and not has_field(page, "Title")
    text = shown(page)
    assert "Chose SQLite." in text and "Compared." in text
    assert "WAL handles several writers" in text and "cursor" in text
    edit(page)
    assert field(page, "Conclusion").value == "Chose SQLite."
    assert field(page, "Status").value == "concluded"


def test_edit_status(page, store):
    open_branch(page, "Option SQLite")
    edit(page)
    field(page, "Status").set_value("parked")
    ok(button(page, "Save").click().run())
    assert store.get_branch("b2").status == "parked"
    assert not has_field(page, "Status") and "⏸\ufe0e parked" in shown(page)


def test_cancel_discards(page, store):
    open_branch(page, "Storage")
    edit(page)
    field(page, "Title").set_value("Changed")
    ok(button(page, "Cancel").click().run())
    assert store.get_branch("b1").title == "Storage" and not has_field(page, "Title")


def test_save_keeps_agents_concurrent_edit(page, store):
    open_branch(page, "Storage")
    edit(page)
    store.update_branch("b1", conclusion="From the agent")
    field(page, "Title").set_value("Data storage")
    ok(button(page, "Save").click().run())
    saved = store.get_branch("b1")
    assert (saved.title, saved.conclusion) == ("Data storage", "From the agent")
    assert "From the agent" in shown(page)


def test_blank_title_is_explained(page, store):
    open_branch(page, "Storage")
    edit(page)
    field(page, "Title").set_value(" ")
    ok(button(page, "Save").click().run())
    assert store.get_branch("b1").title == "Storage"
    assert any("title" in e.value for e in page.error)


def test_add_and_delete_note(page, store):
    open_branch(page, "Storage")
    field(page, "Add a note").set_value("Check backups")
    ok(button(page, "Add note").click().run())
    assert [(n.text, n.agent) for n in store.notes("b1")] == [("Check backups", "you")]
    ok(button(page, "Delete note").click().run())
    assert store.notes("b1") == []


def test_delete_with_children_needs_confirmation(page, store):
    open_branch(page, "Storage")
    edit(page)
    ok(button(page, "Delete branch").click().run())
    assert len(store.all_branches()) == 3
    assert "2 branches" in shown(page)
    ok(button(page, "Yes, delete").click().run())
    assert [b.id for b in store.all_branches()] == ["b0"]
    assert "No branches yet" in shown(page)


def test_root_has_no_status_or_delete(page):
    ok(button(page, "📁 repo").click().run())
    edit(page)
    assert has_field(page, "Title") and not has_field(page, "Status")
    assert not [b for b in page.button if "Delete branch" in b.label]


def test_project_notes_are_reachable(page, store):
    store.add_note("map", "Project-wide idea", branch_id="b0")
    ok(button(page, "📁 repo").click().run())
    assert "Project-wide idea" in shown(page)


def test_link_to_child(page):
    open_branch(page, "Storage")
    ok(button(page, "Child: Option SQLite").click().run())
    assert "Chose SQLite." in shown(page)


def test_filter_keeps_open_panel(page):
    open_branch(page, "Storage")
    page.session_state["show"] = "Concluded"
    ok(page.run())
    assert row(page, "Storage").disabled and not row(page, "Option SQLite").disabled
    assert "Where data lives" in shown(page)


def test_now_works_when_filtered_out(page):
    page.session_state["show"] = "Parked"
    ok(page.run())
    assert "No branches match." in shown(page)
    ok(button(page, "Now:").click().run())
    assert "Where data lives" in shown(page)


def test_search_with_no_matches(page):
    page.session_state["search"] = "kafka"
    ok(page.run())
    assert "No branches match." in shown(page)
    ok(button(page, "Clear filters").click().run())
    assert row(page, "Storage") and page.session_state["search"] == ""


def test_search_finds_branch(page):
    page.session_state["search"] = "sqlite"
    ok(page.run())
    assert not row(page, "Option SQLite").disabled and row(page, "Storage").disabled


def test_reading_view_escapes_agent_text(page, store):
    store.update_branch("b1", title="<img src=x> **loud**")
    store.add_note("s1", "**bold** <b>x</b>", branch_id="b1")
    ok(page.run())
    open_branch(page, "img")
    rendered = [str(e.value) for kind in (page.markdown, page.caption, page.subheader) for e in kind]
    rendered += [b.label for b in page.button]
    assert not [r for r in rendered if "<img" in r or "<b>" in r or "**bold**" in r or "**loud" in r]


def test_opening_another_branch_leaves_edit_mode(page, store):
    open_branch(page, "Storage")
    edit(page)
    field(page, "Title").set_value("Half typed")
    open_branch(page, "Option SQLite")
    assert not has_field(page, "Title") and store.get_branch("b1").title == "Storage"


def test_branch_deleted_elsewhere_is_handled(page, store):
    open_branch(page, "Option SQLite")
    store.delete_branch("b2")
    ok(page.run())
    assert "no longer exists" in shown(page)
    assert not [b for b in page.button if "Edit" in b.label]


def test_save_after_deleted_elsewhere_is_handled(page, store):
    open_branch(page, "Option SQLite")
    edit(page)
    store.delete_branch("b2")
    field(page, "Title").set_value("X")
    ok(button(page, "Save").click().run())
    assert "no longer exists" in shown(page)


# --- the overview of all projects ---

from datetime import UTC, datetime  # noqa: E402

from tangent_mcp.registry import load, register  # noqa: E402
from tangent_mcp.ui.overview import ago, project_cards  # noqa: E402


def test_ago():
    now = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)
    assert [ago(t, now) for t in (
        "2026-12-31T11:59:30+00:00", "2026-12-31T11:55:00+00:00", "2026-12-31T09:00:00+00:00",
        "2026-12-30T08:00:00+00:00", "2026-12-27T12:00:00+00:00", "2026-11-02T12:00:00+00:00", "",
    )] == ["just now", "5 min ago", "3 h ago", "yesterday", "4 days ago", "2026-11-02", "never"]


def make_project(tmp_path, name, *titles):
    folder = tmp_path / name
    (folder / ".git").mkdir(parents=True)
    s = open_store(folder)
    s.ensure_session("s1", "cursor")
    for title in titles:
        s.start_branch("s1", title, f"About {title}")
    register(Path.home(), folder)
    return folder


def test_cards_sorted_by_activity(tmp_path):
    make_project(tmp_path, "older", "A")
    newer = make_project(tmp_path, "newer", "B", "C", "D", "E")
    (tmp_path / "gone").mkdir()
    register(Path.home(), tmp_path / "gone")
    cards = project_cards(Path.home())
    assert [(c.name, c.usable) for c in cards] == [("newer", True), ("older", True), ("gone", False)]
    first = cards[0]
    assert first.folder == newer.resolve() and first.current.title == "E"
    assert first.totals == {"open": 4, "parked": 0, "concluded": 0, "untried": 0}
    assert [b.title for b in first.recent_open] == ["E", "D", "C"]


@pytest.fixture
def overview(tmp_path, monkeypatch):
    make_project(tmp_path, "alpha", "Caching")
    make_project(tmp_path, "beta", "<b>Auth</b>")
    monkeypatch.setattr(sys, "argv", ["app.py"])
    return ok(AppTest.from_file(APP, default_timeout=20).run())


def test_overview_lists_projects(overview):
    text = shown(overview)
    assert "Caching" in text and "<b>Auth</b>" in text and "1 open" in text
    assert not [m for m in overview.markdown if "<b>" in str(m.value)]
    assert button(overview, "beta") and button(overview, "alpha")


def test_card_opens_map(overview):
    overview.session_state["view"] = "List"
    ok(button(overview, "alpha").click().run())
    assert overview.query_params["project"] == "alpha" and row(overview, "Caching")


def test_back_to_all_projects(overview):
    overview.session_state["view"] = "List"
    ok(button(overview, "alpha").click().run())
    ok(row(overview, "Caching").click().run())
    ok(button(overview, "All projects").click().run())
    assert "project" not in overview.query_params
    ok(button(overview, "beta").click().run())
    assert row(overview, "Auth") and "About Caching" not in shown(overview)  # no panel carried over


def test_unlisted_project_param_shows_overview(tmp_path, monkeypatch):
    make_project(tmp_path, "alpha", "Caching")
    monkeypatch.setattr(sys, "argv", ["app.py"])
    at = AppTest.from_file(APP, default_timeout=20)
    at.query_params["project"] = "../../etc"
    ok(at.run())
    assert button(at, "alpha")


def test_remove_missing_project(tmp_path, monkeypatch):
    make_project(tmp_path, "alpha")
    (tmp_path / "gone").mkdir()
    register(Path.home(), tmp_path / "gone")
    monkeypatch.setattr(sys, "argv", ["app.py"])
    at = ok(AppTest.from_file(APP, default_timeout=20).run())
    assert "Not found" in shown(at)
    ok(button(at, "Remove from list").click().run())
    assert load(Path.home()) == [(tmp_path / "alpha").resolve()]


def test_overview_empty(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app.py"])
    at = ok(AppTest.from_file(APP, default_timeout=20).run())
    assert "No projects yet" in shown(at)


def test_overview_survives_broken_project(tmp_path, monkeypatch):
    make_project(tmp_path, "alpha", "Caching")
    corrupt = tmp_path / "corrupt"
    (corrupt / ".tangent").mkdir(parents=True)
    (corrupt / ".tangent" / "tangent.db").write_bytes(b"not a database" * 100)
    register(Path.home(), corrupt)
    monkeypatch.setattr(sys, "argv", ["app.py"])
    at = ok(AppTest.from_file(APP, default_timeout=20).run())
    assert "Caching" in shown(at) and "Can't read" in shown(at)


def test_overview_doesnt_write(tmp_path):
    folder = make_project(tmp_path, "alpha", "Caching")
    data = folder / ".tangent"
    for path in (*data.iterdir(), data):
        path.chmod(0o500 if path.is_dir() else 0o400)
    try:
        [card] = project_cards(Path.home())
        assert card.usable and card.current.title == "Caching"
    finally:
        for path in (data, *data.iterdir()):
            path.chmod(0o700)



# --- questions and untried options ---

from tangent_mcp.ui.tree import QUESTION_COLOR  # noqa: E402


QUESTION_TREE = [
    make("b0", None, "repo"),
    make("b1", "b0", "Which database?", kind="question"),
    make("b2", "b1", "SQLite", status="concluded"),
    make("b3", "b1", "Postgres", status="untried"),
]


def test_question_label_counts_tried():
    question = build_nodes(QUESTION_TREE, "b0")[0]
    assert question.label.startswith("❓") and "1 of 2 tried" in question.label
    assert question.color == QUESTION_COLOR and question.kind == "question"


def test_untried_card_is_dashed_and_grey():
    untried = build_nodes(QUESTION_TREE, "b0")[-1]
    assert (untried.dashed, untried.color) == (True, "#9ca3af") and "◌ untried" in untried.label
    assert not build_nodes(QUESTION_TREE, "b0")[1].dashed


def test_counts_include_untried():
    assert counts(QUESTION_TREE) == {"open": 1, "parked": 0, "concluded": 1, "untried": 1}


@pytest.fixture
def asked(page, store):
    store.offer_options("s1", "Which cache?", ["Redis", "<b>Memory</b>"])
    return ok(page.run())


def test_untried_badge_when_any(asked):
    assert "2 untried" in shown(asked)


def test_no_untried_badge_without_options(page):
    assert "untried" not in shown(page)


def test_question_reading_view(asked, store):
    store.close_branch("s1", "Compared.", "Redis it is.", "concluded")
    ok(asked.run())
    open_branch(asked, "Which cache?")
    text = shown(asked)
    assert "Decided" in text and "Redis it is." in text and "0 of 2 tried" in text
    ok(button(asked, "Option: Redis").click().run())
    assert row(asked, "Redis") and "Which cache?" not in [e.value for e in asked.subheader]


def test_question_reading_view_escapes(asked):
    open_branch(asked, "Which cache?")
    rendered = [str(e.value) for kind in (asked.markdown, asked.caption) for e in kind]
    rendered += [b.label for b in asked.button]
    assert not [r for r in rendered if "<b>" in r]


def test_untried_filter(asked):
    asked.session_state["show"] = "Untried"
    ok(asked.run())
    assert not row(asked, "Redis").disabled and row(asked, "Which cache?").disabled


def test_untried_status_only_under_question(asked):
    open_branch(asked, "Redis")
    edit(asked)
    assert "untried" in field(asked, "Status").options
    open_branch(asked, "Storage")
    edit(asked)
    assert "untried" not in field(asked, "Status").options
