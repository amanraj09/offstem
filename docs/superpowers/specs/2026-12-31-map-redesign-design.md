# Offstem map redesign — Design

Date: 2026-12-31
Status: approved 2026-12-31
Builds on: [2026-12-18-offstem-design.md](2026-12-18-offstem-design.md) §10

## Intent

The map works, but it's hard to follow and looks like a default Streamlit
page. The user wants it better looking and simple to use. The main job (my
reading, which the user accepted) is coming back to see at a glance where
discussions stand. Editing is an occasional fix.

## What's wrong today

- The tree is zoomed out to fit, so node text is tiny and most of the panel is empty.
- Border colors carry status, but nothing explains them.
- "Current" is just a thicker border.
- Opening a branch shows an edit form, and the conclusion is buried in a text box.
- Default Streamlit look: big title, red accent, a useless Deploy button.
- The root box ("demo · open") takes room and says nothing.

## Goals

1. **Summary bar** at the top: project name, counts ("3 open · 1 parked ·
   2 concluded"), and "Now: <current branch>", clickable to open it.
2. **Bigger, clearer tree**: wider cards with title, one-line summary and a
   status badge (icon + word). The current branch is marked "you are here". A
   small legend explains the statuses. The project root is not a card; it
   becomes the header.
3. **Reading view for a branch**: title, status badge, then **Conclusion**
   prominently, then summary, then notes as a clean list, then parent and
   children. All changes happen behind an **Edit** button.
4. **Filter and search**: All / Open / Parked / Concluded, plus a text box
   that matches title and summary.
5. **Calm look**: a consistent theme, no Streamlit menu or Deploy button,
   readable text sizes.

## Non-goals

- No new data, no changes to the store, the MCP server or the agent rules.
- No drag-to-rearrange, no merging branches.
- No dark mode. The map always uses one light theme, so the status colors
  stay readable.

## Anti-goals

- Hiding information that exists today (every field still visible somewhere).
- Losing what the user is typing when the page refreshes.
- Letting text written by an agent render as formatting, HTML or images.

## Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | **Restyle within Streamlit.** Keep `streamlit-flow` for the tree, styled through node styles and markdown content; theme and toolbar via `streamlit run` options; reading view and summary bar from Streamlit's own widgets (`st.badge`, bordered `st.container`, `st.segmented_control`). | Stays inside the current stack and tests. Some limits on exact layout. |
| B | Custom HTML/JS component for the tree and panel. | Full control of the look, but a JavaScript build, a second code base, and tests that can't run in Streamlit's test harness. |
| C | Move the UI off Streamlit (e.g. NiceGUI or a small web app). | Reopens a decision the user made; much more work. |

A was chosen (my call, which the user accepted with the design): everything on
the list is possible with Streamlit 1.69 and the existing component, and it
keeps the swap-later option the original design wanted.

## Decisions

- **Filter and search on the tree**: a branch that doesn't match is hidden, but
  its ancestors stay visible (greyed) so a match never floats without context.
  The root is never a card. The List view applies the same filter.
- **Status badges**: open ○ blue, parked ⏸ amber, concluded ✓ green. Word and
  icon always appear, so color is never the only signal.
- **Current branch**: a "📍 you are here" line on its card and in the summary
  bar. "Current" keeps its meaning from the original design: the current branch
  of the most recently active session.
- **Edit mode** shows today's form (title, short summary, summary, conclusion,
  status) with Save and Cancel. Notes are added and deleted from the reading
  view. Delete branch lives in edit mode, with today's confirmation.
- **Theme** (passed as `streamlit run` options by `offstem ui`): primary
  `#2563eb`, light background, `toolbarMode = minimal`. Base font size slightly
  larger than default.
- **Empty states**: no branches yet → one friendly line explaining that
  branches appear as you talk with a connected agent. A filter with no matches
  → "No branches match" with a way to clear it.
- **The project itself**: clicking the project name in the summary bar opens
  the root's reading view, so notes an agent left on the project stay visible
  even though the root has no card. Like today, the root has no status and
  can't be deleted.
- Agent-written text keeps today's escaping in every new place it appears.

## Left to the builder

- Exact card width, spacing and font sizes.
- Exact wording of labels and empty states, within the above.
- Whether the legend sits above the tree or in the summary bar.
