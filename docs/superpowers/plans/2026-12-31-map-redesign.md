# Map Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Tangent map easy to read at a glance: summary bar, bigger status-labelled cards, a reading view with Edit behind a button, filter and search, and a calm theme.

**Architecture:** Pure logic (badges, counts, filtering, node building) stays in `ui/tree.py` and is unit-tested. `ui/app.py` is reorganised into summary bar, tree, and reading/edit panel. `tangent ui` passes the theme options.

**Tech Stack:** Streamlit 1.69 (`st.badge`, `st.segmented_control`, bordered `st.container`), `streamlit-flow-component`, pytest, `streamlit.testing.v1.AppTest`.

**Spec:** [2026-12-31-map-redesign-design.md](../specs/2026-12-31-map-redesign-design.md), building on [2026-12-18-tangent-design.md](../specs/2026-12-18-tangent-design.md) §10.

## Global Constraints

- No changes to `store.py`, `server.py`, `rules.py`, `setup.py` or the database.
- Status style is exactly: open `○` `#2563eb`, parked `⏸` `#d97706`, concluded `✓` `#16a34a`. The icon and the word always appear together.
- The root is never a card. Clicking the project name opens its reading view, which has no status control and no delete.
- Agent-written text is always passed through `plain()` (titles, summaries, notes, agent names) wherever it is shown as markdown.
- Only the tree and the summary bar refresh every 3 seconds; the reading and edit panel stays outside the refreshing part.
- `tangent ui` adds `--theme.base light`, `--theme.primaryColor #2563eb`, `--theme.baseFontSize 17`, `--client.toolbarMode minimal`, on top of today's privacy options.

## Review Focus

1. **The filter hides the branch that is open in the panel:** the panel stays open. (Task 2: `test_filter_keeps_open_panel`)
2. **The current branch is hidden by the filter:** "Now" in the summary bar still opens it. (Task 2: `test_now_works_when_filtered_out`)
3. **Agent-written markdown or HTML in a title, note or agent name:** shown as plain text in the summary bar and reading view, not as formatting. (Task 2: `test_reading_view_escapes_agent_text`)
4. **The user opens another branch while editing:** the panel leaves edit mode and shows the new branch read-only. Nothing is saved. (Task 2: `test_opening_another_branch_leaves_edit_mode`)
5. **A search that matches nothing:** says so and offers a way to clear it. (Task 2: `test_search_with_no_matches`)

## Files

| File | Change |
|---|---|
| `src/tangent_mcp/ui/tree.py` | Status style, badge text, counts, filtering; `build_nodes` drops the root and supports dimmed context nodes |
| `src/tangent_mcp/ui/app.py` | Summary bar, legend, filter and search, reading view, edit mode |
| `src/tangent_mcp/cli.py` | Theme options |
| `tests/test_ui.py`, `tests/test_cli.py` | Updated and new tests |

---

### Task 1: Tree logic

**Files:** Modify `src/tangent_mcp/ui/tree.py`; test `tests/test_ui.py` (pure-function part).

**Interfaces — Produces:**

```python
STATUS_STYLE: dict[str, tuple[str, str]]   # status -> (icon, color), values from Global Constraints
def badge_text(status: str) -> str          # "○ open", "⏸ parked", "✓ concluded"
def counts(branches: list[Branch]) -> dict[str, int]   # every status key present; root excluded
def matching(branches: list[Branch], status: str | None, query: str) -> tuple[set[str], set[str]]
    # (matches, context): matches pass the status filter (None = all) and contain every
    # query word (case-insensitive) in title or short summary; context = their ancestors
    # that aren't matches. Root is in neither.
@dataclass(frozen=True)
class MapNode:
    id: str; parent_id: str | None; label: str; color: str; is_current: bool; depth: int; dimmed: bool
def build_nodes(branches: list[Branch], active_id: str, status: str | None = None, query: str = "") -> list[MapNode]
```

**Decisions:**
- `build_nodes` leaves out the root. Its children get `parent_id=None` and `depth=0`. Only matches and context nodes are included, depth-first with siblings by id as today. Context nodes have `dimmed=True`.
- `label`: bold title (cut at 80), the short summary (cut at 80) if there is one, then `badge_text`, then `📍 you are here` on the current card. Parts are separated by blank lines, and all agent text goes through `plain()`. `color` comes from `STATUS_STYLE`. Remove `COLORS`.

- [ ] **Step 1: Write the failing tests.** Update the existing tree tests to the new shape (root no longer in the output) and add:

```python
def test_root_is_not_a_card():
    nodes = build_nodes(TREE, "b3")
    assert "b0" not in {n.id for n in nodes}
    assert [(n.id, n.parent_id, n.depth) for n in nodes][:2] == [("b1", None, 0), ("b3", "b1", 1)]

def test_badge_text():
    assert [badge_text(s) for s in ("open", "parked", "concluded")] == ["○ open", "⏸ parked", "✓ concluded"]

def test_counts_exclude_root():
    assert counts(TREE) == {"open": 3, "parked": 1, "concluded": 0}

def test_filter_by_status_keeps_ancestors_as_context():
    assert matching(TREE, "parked", "") == ({"b3"}, {"b1"})
    nodes = build_nodes(TREE, "b0", status="parked")
    assert [(n.id, n.dimmed) for n in nodes] == [("b1", True), ("b3", False)]

def test_search_is_case_insensitive_and_needs_every_word():
    tree = [make("b0", None), make("b1", "b0", "Cache layer", short_summary="Redis or memory")]
    assert matching(tree, None, "redis CACHE")[0] == {"b1"}
    assert matching(tree, None, "redis kafka")[0] == set()

def test_current_card_says_you_are_here():
    labels = {n.id: n.label for n in build_nodes(TREE, "b3")}
    assert "you are here" in labels["b3"] and "you are here" not in labels["b1"]
```

  In `test_label_has_status_and_escapes_html`, assert that `"⏸ parked"` is in the label.
- [ ] **Step 2:** Run `uv run pytest -q tests/test_ui.py -k "not page"`. Expected: the new tests FAIL with an import or assertion error.
- [ ] **Step 3:** Implement the interface in `tree.py`. Leave `changed_fields` and `subtree_size` unchanged.
- [ ] **Step 4:** Run the same command. Expected: all PASS. The page tests may fail until Task 2 lands.
- [ ] **Step 5:** Commit: `feat(map): status badges, counts and filtering`.

---

### Task 2: The page

**Files:** Modify `src/tangent_mcp/ui/app.py`; test `tests/test_ui.py` (page part).

**Interfaces — Consumes:** everything from Task 1; `Store` as today.

**Decisions:**
- **Layout**, top to bottom:
  - A summary bar in a bordered container: the project name as a button that opens the root, the counts as `st.badge`s (`3 open`, `1 parked`, `2 concluded`, colored to match), and `📍 Now: <title>` as a button that opens the current branch. When the current branch is the root, this reads `📍 Now: no branch yet` and is disabled.
  - A controls row: `st.segmented_control("Show", ["All", "Open", "Parked", "Concluded"], key="show")`, defaulting to All; `st.text_input("Search", key="search", placeholder="Find a branch")`; and the Map/List control. There is no legend control: the badges in the summary bar are the legend, and each badge says what it counts.
  - Then the tree (left, 3/5) and the panel (right, 2/5).
- The **summary bar and tree** sit together in the `@st.fragment(run_every=3)`. Filter, search and view are read from `st.session_state`.
- **Map**: card width `260px`, tree height `620`, `min_zoom=0.4`. Dimmed cards get `opacity: 0.45`. The current card gets a `4px` border, others `2px`, in the status color.
- **List**: one button per node, indented as today. The label is title · badge, plus · 📍 for the current branch. Dimmed rows are `disabled=True`.
- **Empty states**: if the project has no branches, show `st.info` saying branches appear here as you talk with a connected agent. If a filter or search matches nothing, show "No branches match." and a `Clear filters` button that resets `show` and `search`.
- **Reading view**, in a bordered container:
  - the title as a subheader, the status `st.badge`, and `📍 you are here` if it's current
  - a caption with the id, the creating agent and when
  - **Conclusion** in `st.success` if set; otherwise the caption "No conclusion yet."
  - **Summary** as plain markdown, if set
  - **Notes**, newest first, each with its text, a caption with agent and time, and a small `Delete note` button; then the add-note form as today
  - **Parent** and **Children** as link buttons
  - an `✏️ Edit` button, except on the root, where it edits title and summaries only
- **Edit mode** (`state.editing = True`): today's form fields, with `Save` and `Cancel` buttons, plus today's delete section underneath. Root: no status, no delete. Save keeps today's changed-fields-only behaviour, then returns to the reading view. Opening any branch sets `editing = False`.
- Keep today's protections: the "updated after you opened it" notice, a branch deleted elsewhere, and escaping.

- [ ] **Step 1: Update and write the failing tests.** Existing page tests that read form fields first click `✏️ Edit`. Each existing behaviour keeps its test. Note that `test_root_has_no_status_or_delete` now opens the root through the project-name button. New tests:
  - `test_summary_bar_counts_and_now`: shows `1 open` and `1 concluded`, and `📍 Now: Storage`
  - `test_reading_view_is_read_only_until_edit`: after opening `Option SQLite`, no text inputs exist; "Chose SQLite." is shown; after `✏️ Edit`, the `Conclusion` field has it
  - `test_cancel_discards`: Edit, change Title, Cancel; the store is unchanged and the reading view is back
  - `test_filter_keeps_open_panel`: open `Storage`, set Show to Concluded; the `Storage` row is disabled (context) and the panel still shows Storage
  - `test_now_works_when_filtered_out`: Show Parked (no matches), click `📍 Now`; the panel opens Storage
  - `test_search_with_no_matches`: search `kafka`; "No branches match." is shown; `Clear filters` brings the rows back
  - `test_reading_view_escapes_agent_text`: a note `**bold** <b>x</b>` and a title with `<img src=x>`; no element's markdown value contains them unescaped
  - `test_opening_another_branch_leaves_edit_mode`: Edit `Storage`, type a title, open `Option SQLite`; no text inputs exist and Storage's title is unchanged
  - `test_project_notes_are_reachable`: add a note on `b0` through `Store`; click the project name; the note is shown
- [ ] **Step 2:** Run `uv run pytest -q tests/test_ui.py`. Expected: the new and updated tests FAIL.
- [ ] **Step 3:** Rewrite `app.py` per the decisions above.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: all PASS.
- [ ] **Step 5: Check it in a browser** with the scratch demo project (`tangent ui <demo>` on a spare port). Confirm:
  - cards are readable without zooming
  - the badges, the current marker and the summary bar look right
  - filter and search work on the Map view
  - clicking a card opens the reading view; Edit, then Save, then the reading view again works
  - text being typed in edit mode survives a refresh
  - a branch added through `Store` appears within about 3 seconds

  Fix what looks wrong, and take a screenshot of the final version for the user.
- [ ] **Step 6:** Commit: `feat(map): summary bar, reading view, filter and search`.

---

### Task 3: Theme

**Files:** Modify `src/tangent_mcp/cli.py`; test `tests/test_cli.py`.

- [ ] **Step 1: Write the failing test.** Extend the expected options in `test_ui_command_is_local_and_private` with the four theme and toolbar options from Global Constraints.
- [ ] **Step 2:** Run `uv run pytest -q tests/test_cli.py`. Expected: FAIL on the options dict.
- [ ] **Step 3:** Add the options to the `streamlit run` argv in `_ui`.
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: all PASS. Restart the demo map and confirm in the browser that there's no Deploy button and the accent is blue.
- [ ] **Step 5:** Commit: `feat(map): calm theme, no Streamlit menu`.
