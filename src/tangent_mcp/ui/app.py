"""The overview of all projects, and each project's map. Started by `tangent ui`,
with a project folder as its argument to open that map first."""

import sys
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

from tangent_mcp.models import Branch, TangentError
from tangent_mcp.project import open_store
from tangent_mcp.registry import is_usable, load, names, register, unregister
from tangent_mcp.store import MAP_SESSION
from tangent_mcp.ui.tree import (
    MapNode,
    badge_text,
    build_nodes,
    changed_fields,
    counts,
    is_new_click,
    plain,
    shown_statuses,
    subtree_size,
    tried_text,
)
from tangent_mcp.ui.overview import ago, project_cards

REFRESH_SECONDS = 3
STATUSES = ["open", "concluded", "parked"]
OPTION_STATUSES = [*STATUSES, "untried"]
FIELDS = ("title", "short_summary", "summary", "conclusion", "status")
SHOW = ["All", "Open", "Parked", "Concluded", "Untried"]
BADGE_COLORS = {"open": "blue", "parked": "orange", "concluded": "green", "untried": "gray"}

HOME = Path.home()
PAGE_STATE = ("opened", "confirm_delete", "editing", "drawn", "flow", "flow_seen", "show", "search")
state = st.session_state

# `tangent ui <folder>` opens that map first; after that the address decides.
if len(sys.argv) > 1 and sys.argv[1] and not state.get("started"):
    first = Path(sys.argv[1]).resolve()
    register(HOME, first)
    st.query_params["project"] = next(n for n, f in names(load(HOME)).items() if f == first)
state.started = True

usable = {n: f for n, f in names(load(HOME)).items() if is_usable(f)}
chosen = st.query_params.get("project")


@st.fragment(run_every=3)
def overview() -> None:
    cards = project_cards(HOME)
    if not cards:
        st.info("No projects yet. Run `tangent init` in a project folder.")
        return
    now = datetime.now(UTC)
    columns = st.columns(2, gap="medium")
    for i, card in enumerate(cards):
        with columns[i % 2].container(border=True):
            if not card.usable:
                st.markdown(f"**{plain(card.name)}**")
                if card.error:
                    st.caption(f"Can't read {plain(str(card.folder))}: {plain(card.error)}")
                    continue
                st.caption(f"Not found at {plain(str(card.folder))}")
                if st.button("Remove from list", key=f"remove-{i}", type="tertiary"):
                    unregister(HOME, card.folder)
                    st.rerun()
                continue
            if st.button(f"📁 **{plain(card.name)}** →", key=f"open-{i}", type="tertiary"):
                st.query_params["project"] = card.name
                st.rerun(scope="app")
            st.caption(f"{plain(str(card.folder))} · {ago(card.last_activity, now)}")
            with st.container(horizontal=True, gap="small"):
                for status in shown_statuses(card.totals):
                    st.badge(f"{card.totals[status]} {status}", color=BADGE_COLORS[status])
            if card.current.parent_id is None:
                st.caption("📍 No branch yet")
            else:
                st.markdown(f"📍 Now: **{plain(card.current.title)}**")
            for branch in card.recent_open:
                st.markdown(f"{badge_text('open')[0]} {plain(branch.title)}")


if chosen not in usable:
    st.set_page_config(page_title="Tangent", page_icon="🌿", layout="wide")
    st.title("Tangent")
    st.caption("Your projects, most recently discussed first. Click one to open its map.")
    overview()
    st.stop()

project = usable[chosen]
st.set_page_config(page_title=f"Tangent · {project.name}", page_icon="🌿", layout="wide")
store = open_store(project)
if state.get("shown_project") != project:  # nothing carries over from another map
    for key in PAGE_STATE:
        state.pop(key, None)
    state.shown_project = project
state.setdefault("opened", None)  # the Branch as it was when the user opened or began editing it
state.setdefault("version", 0)  # new widget keys each time a branch is (re)opened
state.setdefault("confirm_delete", None)
state.setdefault("editing", False)
state.setdefault("show", "All")
state.setdefault("search", "")
state.setdefault("view", "Map")


def open_branch(branch_id: str | None) -> None:
    try:
        state.opened = store.get_branch(branch_id) if branch_id else None
    except TangentError:  # deleted since the page was drawn
        state.opened = None
    state.version += 1
    state.confirm_delete = None
    state.editing = False


def go(branch_id: str) -> None:
    open_branch(branch_id)
    st.rerun()


def clear_filters() -> None:
    # Clicked inside the tree fragment, which can't redraw the controls above it:
    # ask for a full run, which clears them before they are drawn.
    state.clear_filters = True
    st.rerun()


def status_filter() -> str | None:
    show = state.show or "All"
    return None if show == "All" else show.lower()


def when(timestamp: str) -> str:
    return f"{timestamp[:16].replace('T', ' ')} UTC"


# --- top of the page ---


@st.fragment(run_every=REFRESH_SECONDS)
def summary_bar() -> None:
    branches = store.all_branches()
    active = store.get_branch(store.active_branch_id())
    with st.container(border=True, horizontal=True, vertical_alignment="center", gap="medium"):
        if st.button(f"📁 {plain(project.name)}", type="tertiary", help="Project notes"):
            go("b0")
        totals = counts(branches)
        for status in shown_statuses(totals):
            st.badge(
                f"{totals[status]} {status}",
                icon=None,
                color=BADGE_COLORS[status],
            )
        now = "no branch yet" if active.parent_id is None else plain(active.title)
        if st.button(f"📍 Now: {now}", disabled=active.parent_id is None):
            go(active.id)


def controls() -> None:
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium"):
        st.segmented_control("Show", SHOW, key="show")
        st.text_input("Search", key="search", placeholder="Find a branch", width=260)
        st.segmented_control("View", ["Map", "List"], key="view")


# --- the tree ---


def draw_map(nodes: list[MapNode]) -> str | None:
    """Draw the tree; return the id of a node that was just clicked."""
    from streamlit_flow import streamlit_flow
    from streamlit_flow.elements import StreamlitFlowEdge, StreamlitFlowNode
    from streamlit_flow.layouts import LayeredLayout
    from streamlit_flow.state import StreamlitFlowState

    # A new state resets pan, zoom and selection, so only make one on a change.
    if state.get("drawn") != nodes:
        if [n.id for n in state.get("drawn") or []] != [n.id for n in nodes]:
            # Different cards (a filter, a search, a new branch): a fresh map,
            # fitted to them. Same cards with new text keep the user's view.
            state.map_key = state.get("map_key", 0) + 1
        state.drawn = nodes
        # An invisible hub joins the top-level branches, so they're laid out as
        # one tree side by side instead of as separate trees scattered around.
        hub = StreamlitFlowNode(
            id="hub", pos=(0, 0), data={"content": ""}, node_type="input",
            draggable=False, selectable=False,
            style={"width": "1px", "height": "1px", "opacity": 0, "padding": 0, "border": "none"},
        )
        state.flow = StreamlitFlowState(
            nodes=[hub, *[
                StreamlitFlowNode(
                    id=n.id,
                    pos=(0, 0),
                    data={"content": n.label},
                    node_type="default",
                    draggable=False,
                    style={
                        "width": "230px",
                        "padding": "10px 12px",
                        "fontSize": "14px",
                        "textAlign": "left",
                        "color": "#111827",
                        "background": "#ffffff",
                        "borderRadius": "10px",
                        "border": f"{4 if n.is_current else 2}px"
                        f" {'dashed' if n.dashed else 'solid'} {n.color}",
                        "boxShadow": "0 1px 3px rgba(15, 23, 42, 0.08)",
                        "opacity": 0.45 if n.dimmed else 1,
                    },
                )
                for n in nodes
            ]],
            edges=[
                StreamlitFlowEdge(
                    id=f"{n.parent_id or 'hub'}-{n.id}",
                    source=n.parent_id or "hub",
                    target=n.id,
                    style={} if n.parent_id else {"opacity": 0},
                )
                for n in nodes
            ],
        )
    before = state.flow.timestamp
    state.flow = streamlit_flow(
        f"map-{state.map_key}",
        state.flow,
        height=540,
        fit_view=True,
        layout=LayeredLayout("down", node_node_spacing=24, node_layer_spacing=48),
        get_node_on_click=True,
        min_zoom=0.8,
        hide_watermark=True,
    )
    if not is_new_click(state.flow.timestamp, before, state.get("flow_seen")):
        return None
    state.flow_seen = state.flow.timestamp
    clicked = state.flow.selected_id
    return None if clicked == "hub" else clicked


def draw_list(nodes: list[MapNode]) -> str | None:
    clicked = None
    for n in nodes:
        label = n.label.replace("📍 you are here", "📍").replace("\n\n", " · ")
        # Indent with a column; cap it so deep trees stay readable.
        indent = min(n.depth, 8) * 0.05
        slot = st.columns([indent, 1 - indent])[1] if indent else st
        if slot.button(label, key=f"list-{n.id}", disabled=n.dimmed, type="tertiary"):
            clicked = n.id
    return clicked


@st.fragment(run_every=REFRESH_SECONDS)
def tree() -> None:
    branches = store.all_branches()
    if len(branches) == 1:
        st.info("No branches yet. They appear here as you talk with a connected agent.")
        return
    nodes = build_nodes(branches, store.active_branch_id(), status_filter(), state.search)
    if not nodes:
        st.info("No branches match.")
        if st.button("Clear filters"):
            clear_filters()
        return
    clicked = draw_map(nodes) if state.view == "Map" else draw_list(nodes)
    if clicked:
        go(clicked)


# --- the panel ---


def reading_view(branch: Branch) -> None:
    is_root = branch.parent_id is None
    with st.container(border=True):
        st.subheader(plain(branch.title))
        if is_root:
            st.caption("The project itself: notes an agent left outside any branch.")
        else:
            with st.container(horizontal=True, gap="small"):
                if branch.kind == "question":
                    st.badge("❓ question", color="violet")
                st.badge(badge_text(branch.status), color=BADGE_COLORS.get(branch.status, "gray"))
                if branch.id == store.active_branch_id():
                    st.badge("📍 you are here", color="gray")
            st.caption(
                f"{branch.id} · started by {plain(branch.created_by_agent)},"
                f" {when(branch.created_at)}"
            )
        if branch.short_summary:
            st.markdown(plain(branch.short_summary))
        options = store.children(branch.id) if branch.kind == "question" else []
        if branch.conclusion:
            if branch.kind == "question":
                st.markdown("**Decided**")
            st.success(plain(branch.conclusion), icon="✅")
        elif branch.kind == "question":
            st.caption("Not decided yet.")
        elif not is_root:
            st.caption("No conclusion yet.")
        if options:
            st.markdown(f"**Options** · {tried_text(options)}")
            for option in options:
                link("Option", option)
        if branch.summary:
            st.markdown("**Summary**")
            st.markdown(plain(branch.summary))
        if st.button("✏️ Edit"):
            state.opened = branch
            state.version += 1
            state.editing = True
            st.rerun()
    notes_section(branch)
    if branch.parent_id and branch.parent_id != "b0":
        link("Parent", store.get_branch(branch.parent_id))
    if branch.kind != "question":
        for child in store.children(branch.id):
            link("Child", child)


def link(label: str, branch: Branch) -> None:
    text = f"{label}: {plain(branch.title)} · {badge_text(branch.status)}"
    if st.button(text, key=f"link-{branch.id}", type="tertiary"):
        go(branch.id)


def notes_section(branch: Branch) -> None:
    notes = store.notes(branch.id)
    st.markdown(f"**Notes** ({len(notes)})")
    for note in notes:
        with st.container(border=True):
            st.text(note.text)
            caption, action = st.columns([3, 1], vertical_alignment="center")
            caption.caption(f"{plain(note.agent)}, {when(note.created_at)}")
            if action.button("Delete note", key=f"note-{note.id}", type="tertiary"):
                store.delete_note(note.id)
                st.rerun()
    with st.form(f"add-note-{branch.id}", clear_on_submit=True, border=False):
        text = st.text_area("Add a note", height=68, placeholder="Something worth keeping")
        if st.form_submit_button("Add note"):
            try:
                store.add_note(MAP_SESSION, text, branch.id)
            except TangentError as e:
                st.error(str(e))
            else:
                st.rerun()


def edit_form(opened: Branch, current: Branch) -> None:
    key = f"{opened.id}-{state.version}"
    is_root = opened.parent_id is None
    if changed_fields(opened, {name: getattr(current, name) for name in FIELDS}):
        st.info("An agent updated this branch while you were editing. Saving keeps"
                " their changes to fields you didn't touch.")
    with st.form(f"edit-{key}"):
        st.subheader(f"Edit: {plain(opened.title)}")
        edited = {
            "title": st.text_input("Title", opened.title, key=f"title-{key}"),
            "short_summary": st.text_input(
                "Short summary", opened.short_summary, key=f"short-{key}"
            ),
            "summary": st.text_area("Summary", opened.summary, key=f"summary-{key}"),
            "conclusion": st.text_area("Conclusion", opened.conclusion, key=f"conclusion-{key}"),
        }
        if not is_root:
            parent = store.get_branch(opened.parent_id)
            choices = OPTION_STATUSES if parent.kind == "question" else STATUSES
            if opened.status not in choices:
                choices = [*choices, opened.status]
            edited["status"] = st.selectbox(
                "Status", choices, choices.index(opened.status), key=f"status-{key}"
            )
        save, cancel = st.columns(2)
        if save.form_submit_button("Save", type="primary", width="stretch"):
            try:
                # Only what the user changed: an agent may have edited the rest.
                store.update_branch(opened.id, **changed_fields(opened, edited))
            except TangentError as e:
                st.error(str(e))
            else:
                go(opened.id)
        if cancel.form_submit_button("Cancel", width="stretch"):
            go(opened.id)
    delete_section(opened)


def delete_section(branch: Branch) -> None:
    if branch.parent_id is None:
        return
    size = subtree_size(store.all_branches(), branch.id)
    confirmed = False
    if state.confirm_delete != branch.id:
        if st.button("Delete branch", icon="🗑️", type="tertiary"):
            if size == 1:
                confirmed = True
            else:
                state.confirm_delete = branch.id
                st.rerun()
    else:
        st.warning(f"This deletes {size} branches: this one and everything under it.")
        yes, no = st.columns(2)
        confirmed = yes.button("Yes, delete", type="primary", width="stretch")
        if no.button("Cancel", key="cancel-delete", width="stretch"):
            state.confirm_delete = None
            st.rerun()
    if confirmed:
        store.delete_branch(branch.id)
        open_branch(None)
        st.rerun()


def panel() -> None:
    opened: Branch | None = state.opened
    if opened is None:
        st.caption("Click a branch to see what was discussed and decided.")
        return
    try:
        branch = store.get_branch(opened.id)
    except TangentError:
        open_branch(None)
        st.warning("That branch no longer exists.")
        return
    if state.editing:
        edit_form(opened, branch)
    else:
        reading_view(branch)


if state.pop("clear_filters", False):
    state.show, state.search = "All", ""
if st.button("← All projects", type="tertiary"):
    del st.query_params["project"]
    st.rerun()
summary_bar()
controls()
left, right = st.columns([3, 2], gap="large")
with left:
    tree()
with right:
    panel()
