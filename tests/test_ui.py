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
    assert "<b>x</b>" not in label and "⏸ parked" in label and "y" * 81 not in label


def test_status_colors_differ():
    branches = [make("b0", None), make("b1", "b0"), make("b2", "b0", status="parked"),
                make("b3", "b0", status="concluded")]
    assert [n.color for n in build_nodes(branches, "b0")] == ["#2563eb", "#d97706", "#16a34a"]


def test_badge_text():
    assert [badge_text(s) for s in ("open", "parked", "concluded")] == [
        "○ open", "⏸ parked", "✓ concluded",
    ]


def test_counts_exclude_root():
    assert counts(TREE) == {"open": 3, "parked": 1, "concluded": 0}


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
    return "\n".join(str(e.value) for kind in (at.markdown, at.caption, at.text, at.warning, at.info)
                     for e in kind)


def button(at, label):
    return next(b for b in at.button if label in b.label)


def field(at, label):
    return next(w for w in [*at.text_input, *at.text_area, *at.selectbox] if w.label == label)


def open_branch(at, title):
    return ok(button(at, title).click().run())


def test_lists_branches_and_opens_detail(page):
    labels = [b.label for b in page.button]
    assert any("Storage" in label and "● current" in label for label in labels)
    open_branch(page, "Option SQLite")
    assert field(page, "Conclusion").value == "Chose SQLite."
    assert field(page, "Status").value == "concluded"
    assert "WAL handles several writers" in shown(page) and "cursor" in shown(page)


def test_edit_status(page, store):
    open_branch(page, "Option SQLite")
    field(page, "Status").set_value("parked")
    ok(button(page, "Save").click().run())
    assert store.get_branch("b2").status == "parked"
    assert field(page, "Status").value == "parked"


def test_save_keeps_agents_concurrent_edit(page, store):
    open_branch(page, "Storage")
    store.update_branch("b1", conclusion="From the agent")
    field(page, "Title").set_value("Data storage")
    ok(button(page, "Save").click().run())
    saved = store.get_branch("b1")
    assert (saved.title, saved.conclusion) == ("Data storage", "From the agent")
    assert field(page, "Conclusion").value == "From the agent"


def test_blank_title_is_explained(page, store):
    open_branch(page, "Storage")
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
    ok(button(page, "Delete branch").click().run())
    assert len(store.all_branches()) == 3
    assert "2 branches" in shown(page)
    ok(button(page, "Yes, delete").click().run())
    assert [b.id for b in store.all_branches()] == ["b0"]


def test_root_has_no_status_or_delete(page):
    open_branch(page, "repo")
    assert not [w for w in page.selectbox if w.label == "Status"]
    assert not [b for b in page.button if "Delete branch" in b.label]


def test_branch_deleted_elsewhere_is_handled(page, store):
    open_branch(page, "Option SQLite")
    store.delete_branch("b2")
    ok(page.run())
    assert "no longer exists" in shown(page)
    assert not [b for b in page.button if "Save" in b.label]


def test_save_after_deleted_elsewhere_is_handled(page, store):
    open_branch(page, "Option SQLite")
    store.delete_branch("b2")
    field(page, "Title").set_value("X")
    ok(button(page, "Save").click().run())
    assert "no longer exists" in shown(page)
