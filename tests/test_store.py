import multiprocessing

import pytest

from tangent_mcp.models import TangentError
from tangent_mcp.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db", "demo")
    s.ensure_session("s1", "claude-code")
    return s


def test_new_project_has_open_root(store):
    root = store.get_branch("b0")
    assert (root.title, root.parent_id, root.status) == ("demo", None, "open")


def test_start_nests_under_current_and_becomes_current(store):
    a = store.start_branch("s1", "Build approach", "How to build it")
    b = store.start_branch("s1", "Option A", "Agent reports")
    assert (a.id, a.parent_id, b.id, b.parent_id) == ("b1", "b0", "b2", "b1")
    assert store.current_branch("s1").id == "b2"
    assert b.created_by_agent == "claude-code" and b.created_in_session == "s1"


def test_start_with_explicit_parent(store):
    store.start_branch("s1", "A", "a")
    assert store.start_branch("s1", "B", "b", parent_id="b0").parent_id == "b0"


def test_leaving_without_closing_stays_open(store):
    store.start_branch("s1", "A", "a")
    store.start_branch("s1", "B", "b", parent_id="b0")
    assert store.get_branch("b1").status == "open"


def test_close_saves_and_moves_to_parent(store):
    store.start_branch("s1", "A", "a")
    closed = store.close_branch("s1", "We compared.", "Chose SQLite.", "concluded")
    assert (closed.summary, closed.conclusion, closed.status) == (
        "We compared.",
        "Chose SQLite.",
        "concluded",
    )
    assert store.current_branch("s1").id == "b0"


def test_closing_another_branch_keeps_position(store):
    store.start_branch("s1", "A", "a")
    store.start_branch("s1", "B", "b", parent_id="b0")
    store.close_branch("s1", "s", "c", "parked", branch_id="b1")
    assert store.get_branch("b1").status == "parked"
    assert store.current_branch("s1").id == "b2"


@pytest.mark.parametrize("status", ["concluded", "parked"])
def test_switch_reopens(store, status):
    store.start_branch("s1", "A", "a")
    store.close_branch("s1", "s", "c", status)
    b = store.switch_branch("s1", "b1")
    assert b.status == "open" and b.conclusion == "c"
    assert store.current_branch("s1").id == "b1"


def test_root_cannot_be_closed_or_deleted(store):
    with pytest.raises(TangentError):
        store.close_branch("s1", "s", "c", "concluded")
    with pytest.raises(TangentError):
        store.delete_branch("b0")


def test_sessions_have_independent_positions(store):
    store.ensure_session("s2", "cursor")
    store.start_branch("s1", "A", "a")
    assert store.current_branch("s2").id == "b0"
    assert store.active_branch_id() == "b1"
    store.ensure_session("s2", "cursor")
    assert store.active_branch_id() == "b0"


def test_unknown_session_is_an_error(store):
    with pytest.raises(TangentError):
        store.start_branch("nope", "A", "a")


def test_delete_removes_subtree_moves_sessions_and_never_reuses_ids(store):
    store.start_branch("s1", "A", "a")
    store.start_branch("s1", "B", "b")
    store.start_branch("s1", "C", "c")
    store.delete_branch("b2")
    assert [b.id for b in store.all_branches()] == ["b0", "b1"]
    assert store.current_branch("s1").id == "b1"
    assert store.start_branch("s1", "D", "d").id == "b4"


def test_unfinished_is_open_and_parked_newest_first(store):
    for title in "ABC":
        store.start_branch("s1", title, "x", parent_id="b0")
    store.close_branch("s1", "s", "c", "concluded", branch_id="b2")
    store.close_branch("s1", "s", "c", "parked", branch_id="b1")
    assert [b.id for b in store.unfinished()] == ["b1", "b3"]
    store.add_note("s1", "still thinking", branch_id="b3")
    assert [b.id for b in store.unfinished()] == ["b3", "b1"]


def test_find_covers_all_statuses_and_notes_best_match_first(store):
    store.start_branch("s1", "Caching", "Redis or memory")
    store.add_note("s1", "TTL matters")
    store.close_branch("s1", "s", "c", "concluded")
    store.start_branch("s1", "Storage", "memory limits")
    assert [b.id for b in store.find("caching MEMORY")] == ["b1", "b2"]
    assert [b.id for b in store.find("ttl")] == ["b1"]
    assert store.find("100%") == []
    assert store.find("memory", limit=1)[0].id == "b2"


def test_ids_are_forgiving_and_unknown_id_is_clear(store):
    store.start_branch("s1", "A", "a")
    assert store.get_branch("B1").id == store.get_branch("1").id == "b1"
    with pytest.raises(TangentError, match="b99"):
        store.get_branch("b99")
    with pytest.raises(TangentError, match="Caching"):
        store.get_branch("Caching")


def test_text_rules(store):
    assert store.start_branch("s1", " A\nB ", "x\n\ny").title == "A B"
    assert store.get_branch("b1").short_summary == "x y"
    with pytest.raises(TangentError):
        store.start_branch("s1", "  ", "x")
    with pytest.raises(TangentError):
        store.add_note("s1", " \n")


def test_notes_newest_first_and_deletable(store):
    first = store.add_note("s1", "one")
    second = store.add_note("s1", "two")
    assert [n.text for n in store.notes("b0")] == ["two", "one"]
    assert (first.agent, first.session, first.branch_id) == ("claude-code", "s1", "b0")
    store.delete_note(second.id)
    assert [n.text for n in store.notes("b0")] == ["one"]


def test_note_from_the_map(store):
    note = store.add_note("map", "my own note", branch_id="b0")
    assert (note.agent, note.session) == ("you", "map")
    with pytest.raises(TangentError):
        store.add_note("map", "where does this go?")


def test_update_changes_only_given_fields_and_rejects_unknown(store):
    store.start_branch("s1", "A", "a")
    updated = store.update_branch("b1", status="parked")
    assert (updated.title, updated.status) == ("A", "parked")
    with pytest.raises(TangentError):
        store.update_branch("b1", id="b9")
    with pytest.raises(TangentError):
        store.update_branch("b1", status="done")
    with pytest.raises(TangentError):
        store.update_branch("b1", title=" ")


def test_root_status_cannot_be_changed(store):
    with pytest.raises(TangentError):
        store.update_branch("b0", status="parked")


def _use_project(db_path, name):
    s = Store(db_path, "demo")
    s.ensure_session(name, "agent")
    for i in range(25):
        s.start_branch(name, f"{name}-{i}", "x", parent_id="b0")


def test_concurrent_first_use(tmp_path):
    db = tmp_path / "t.db"
    ctx = multiprocessing.get_context("spawn")
    workers = [ctx.Process(target=_use_project, args=(db, f"s{n}")) for n in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join(60)
    assert [w.exitcode for w in workers] == [0, 0, 0, 0]
    branches = Store(db, "demo").all_branches()
    assert len({b.id for b in branches}) == len(branches) == 101
    assert [b.id for b in branches if b.parent_id is None] == ["b0"]


def test_close_after_map_deletion_does_not_overwrite_the_parent(store):
    store.start_branch("s1", "Parent", "p")
    store.update_branch("b1", summary="Parent's own summary")
    store.start_branch("s1", "Child", "c")
    store.delete_branch("b2")
    with pytest.raises(TangentError, match="Child.*deleted.*b1"):
        store.close_branch("s1", "Child's summary", "c", "concluded")
    parent = store.get_branch("b1")
    assert (parent.summary, parent.status) == ("Parent's own summary", "open")
    # Told once; closing the parent on purpose then works.
    assert store.close_branch("s1", "s", "c", "concluded").id == "b1"


def test_note_after_map_deletion_does_not_land_on_the_parent(store):
    store.start_branch("s1", "Child", "c")
    store.delete_branch("b1")
    with pytest.raises(TangentError, match="deleted"):
        store.add_note("s1", "about the child")
    assert store.notes("b0") == []
    assert store.add_note("s1", "on purpose").branch_id == "b0"


def test_moving_on_after_map_deletion_just_works(store):
    store.start_branch("s1", "A", "a")
    store.delete_branch("b1")
    store.start_branch("s1", "B", "b")
    assert store.close_branch("s1", "s", "c", "concluded").id == "b2"


def test_last_activity(store):
    before = store.last_activity()
    store.ensure_session("map", "you")
    assert store.last_activity() == before  # the map looking isn't activity
    branch = store.start_branch("s1", "A", "a")
    assert store.last_activity() >= branch.updated_at >= before
