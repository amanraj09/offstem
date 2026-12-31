"""The map page. Started by `tangent ui` with the project folder as its argument."""

import sys
from pathlib import Path

import streamlit as st

from tangent_mcp.models import Branch, TangentError
from tangent_mcp.project import open_store
from tangent_mcp.store import MAP_SESSION
from tangent_mcp.ui.tree import MapNode, build_nodes, changed_fields, plain, subtree_size

REFRESH_SECONDS = 3
STATUSES = ["open", "concluded", "parked"]
FIELDS = ("title", "short_summary", "summary", "conclusion", "status")

project = Path(sys.argv[1])
st.set_page_config(page_title=f"Tangent · {project.name}", page_icon="🌿", layout="wide")
store = open_store(project)
state = st.session_state
state.setdefault("opened", None)  # the Branch as it was when the user opened it
state.setdefault("version", 0)  # new widget keys each time a branch is (re)opened
state.setdefault("confirm_delete", None)


def open_branch(branch_id: str | None) -> None:
    try:
        state.opened = store.get_branch(branch_id) if branch_id else None
    except TangentError:  # deleted since the page was drawn
        state.opened = None
    state.version += 1
    state.confirm_delete = None


def draw_map(nodes: list[MapNode]) -> str | None:
    """Draw the tree; return the id of a node that was just clicked."""
    from streamlit_flow import streamlit_flow
    from streamlit_flow.elements import StreamlitFlowEdge, StreamlitFlowNode
    from streamlit_flow.layouts import TreeLayout
    from streamlit_flow.state import StreamlitFlowState

    # A new state resets pan, zoom and selection, so only make one on a change.
    if state.get("drawn") != nodes:
        state.drawn = nodes
        state.flow = StreamlitFlowState(
            nodes=[
                StreamlitFlowNode(
                    id=n.id,
                    pos=(0, 0),
                    data={"content": n.label},
                    node_type="input" if n.parent_id is None else "default",
                    draggable=False,
                    style={
                        "width": "220px",
                        "color": "#111827",
                        "background": "#ffffff",
                        "border": f"{5 if n.is_current else 2}px solid {n.color}",
                    },
                )
                for n in nodes
            ],
            edges=[
                StreamlitFlowEdge(id=f"{n.parent_id}-{n.id}", source=n.parent_id, target=n.id)
                for n in nodes
                if n.parent_id
            ],
        )
    before = state.flow.timestamp
    state.flow = streamlit_flow(
        "map",
        state.flow,
        height=650,
        fit_view=True,
        layout=TreeLayout("down"),
        get_node_on_click=True,
        min_zoom=0.1,
    )
    return state.flow.selected_id if state.flow.timestamp != before else None


def draw_list(nodes: list[MapNode]) -> str | None:
    clicked = None
    for n in nodes:
        label = n.label.replace("\n\n", " · ") + (" · ● current" if n.is_current else "")
        # Indent with a column; cap it so deep trees stay readable.
        indent = min(n.depth, 8) * 0.05
        slot = st.columns([indent, 1 - indent])[1] if indent else st
        if slot.button(label, key=f"list-{n.id}"):
            clicked = n.id
    return clicked


@st.fragment(run_every=REFRESH_SECONDS)
def tree() -> None:
    nodes = build_nodes(store.all_branches(), store.active_branch_id())
    if len(nodes) == 1:
        st.info("No branches yet. They appear here as you talk with a connected agent.")
    clicked = draw_map(nodes) if state.view == "Map" else draw_list(nodes)
    if clicked:
        open_branch(clicked)
        st.rerun()


def edit_form(opened: Branch) -> None:
    key = f"{opened.id}-{state.version}"
    is_root = opened.parent_id is None
    with st.form(f"edit-{key}"):
        edited = {
            "title": st.text_input("Title", opened.title, key=f"title-{key}"),
            "short_summary": st.text_input(
                "Short summary", opened.short_summary, key=f"short-{key}"
            ),
            "summary": st.text_area("Summary", opened.summary, key=f"summary-{key}"),
            "conclusion": st.text_area("Conclusion", opened.conclusion, key=f"conclusion-{key}"),
        }
        if not is_root:
            edited["status"] = st.selectbox(
                "Status", STATUSES, STATUSES.index(opened.status), key=f"status-{key}"
            )
        if st.form_submit_button("Save", type="primary"):
            try:
                # Only what the user changed: an agent may have edited the rest.
                store.update_branch(opened.id, **changed_fields(opened, edited))
            except TangentError as e:
                st.error(str(e))
            else:
                open_branch(opened.id)
                st.rerun()


def notes_section(branch: Branch) -> None:
    st.subheader("Notes")
    for note in store.notes(branch.id):
        text, action = st.columns([5, 1])
        text.text(note.text)
        text.caption(f"{plain(note.agent)}, {when(note.created_at)}")
        if action.button("Delete note", key=f"note-{note.id}"):
            store.delete_note(note.id)
            st.rerun()
    with st.form(f"add-note-{branch.id}", clear_on_submit=True):
        text = st.text_area("Add a note")
        if st.form_submit_button("Add note"):
            try:
                store.add_note(MAP_SESSION, text, branch.id)
            except TangentError as e:
                st.error(str(e))
            else:
                st.rerun()


def delete_section(branch: Branch) -> None:
    if branch.parent_id is None:
        return
    st.divider()
    size = subtree_size(store.all_branches(), branch.id)
    confirmed = False
    if state.confirm_delete != branch.id:
        if st.button("Delete branch"):
            if size == 1:
                confirmed = True
            else:
                state.confirm_delete = branch.id
                st.rerun()
    else:
        st.warning(f"This deletes {size} branches: this one and everything under it.")
        confirmed = st.button("Yes, delete", type="primary")
        if st.button("Cancel"):
            state.confirm_delete = None
            st.rerun()
    if confirmed:
        store.delete_branch(branch.id)
        open_branch(None)
        st.rerun()


def when(timestamp: str) -> str:
    return f"{timestamp[:16].replace('T', ' ')} UTC"


def link(label: str, branch: Branch) -> None:
    if st.button(f"{label}: {plain(branch.title)}", key=f"link-{branch.id}"):
        open_branch(branch.id)
        st.rerun()


def detail() -> None:
    opened: Branch | None = state.opened
    if opened is None:
        st.caption("Click a branch to see its details.")
        return
    try:
        branch = store.get_branch(opened.id)
    except TangentError:
        open_branch(None)
        st.warning("That branch no longer exists.")
        return
    st.caption(
        f"{branch.id} · started by {plain(branch.created_by_agent)}, {when(branch.created_at)}"
    )
    if changed_fields(opened, {name: getattr(branch, name) for name in FIELDS}):
        st.info("An agent updated this branch after you opened it.")
        if st.button("Show the latest"):
            open_branch(branch.id)
            st.rerun()
    edit_form(opened)
    notes_section(branch)
    if branch.parent_id:
        link("Parent", store.get_branch(branch.parent_id))
    for child in store.children(branch.id):
        link("Child", child)
    delete_section(branch)


st.title(f"Tangent · {plain(project.name)}")
left, right = st.columns([3, 2])
with left:
    st.radio("View", ["Map", "List"], key="view", horizontal=True)
    tree()
with right:
    detail()
