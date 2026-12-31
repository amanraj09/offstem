# Questions and Options Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record the options an agent offers as a question with untried options, keep the
path back to it, answer "where was I?", and show questions on the map.

**Architecture:** Questions are branches with `kind='question'`. Options are their
children, starting as `untried`. The store migrates old databases by rebuilding the
`branches` table. A new tool, a path in the footer, and an unfinished-questions section in
`tangent_status` serve the agent. Cards and filters serve the map.

**Tech Stack:** Python 3.11+, MCP SDK 2.3, SQLite, Streamlit 1.69.

**Spec:** `docs/superpowers/specs/2026-12-31-questions-design.md`

## Global Constraints

- Statuses: `open`, `parked`, `concluded`, `untried`. Kinds: `topic`, `question`.
- `offer_options` takes 2 to 8 options. Fewer or more is a TangentError, and nothing is
  written.
- Footer:
  `Tangent · <project> · current: "<title>" (<id>, <status>) · path: A › B`
  - The path part appears only when there are ancestors below the root.
  - Each title is cut to 40 characters.
  - With more than 4 ancestors, show the first, "…", and the last 3.
  - The whole footer is at most 300 characters.
- The back line reads exactly:
  `Back at question b4 "Which database?". Tried: SQLite (concluded). Untried: Postgres, Plain files.`
  Omit a part when its list is empty.
- `tangent_status` lists at most 10 unfinished questions (open or parked, with at least one
  untried option).
- Question color: `#7c3aed`. Untried: `#9ca3af`, dashed border, badge "◌ untried".
- Schema plus instructions stay under 8000 characters.

## Review Focus

1. **An old database with notes and sessions is migrated:**
   - ids, notes, sessions and the AUTOINCREMENT counter survive;
   - nothing is deleted through cascades.
   (Task 1: `test_migration_keeps_everything`)
2. **Two stores open the same old database at once:** one migration, and no error.
   (Task 1: `test_concurrent_migration`)
3. **The same options offered twice:** no duplicate question and no duplicate options.
   (Task 1: `test_offer_twice_reuses`)
4. **A read-only peek at an old, unmigrated database works.**
   (Task 1: `test_peek_old_database`)
5. **Agent text in options is escaped on the map.**
   (Task 3: `test_question_reading_view_escapes`)

---

### Task 1: Store

**Files:**
- Modify: `src/tangent_mcp/models.py`, `src/tangent_mcp/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Produces:
  - `Status` gains `"untried"`.
  - `Branch.kind: str = "topic"`, as the last field.
  - `Store.offer_options(session_id, question, options, parent_id=None) -> tuple[Branch, list[Branch]]`
  - `Store.path(branch_id) -> list[Branch]`: ancestors below the root, top first.
  - `Store.unfinished_questions(limit=10) -> list[tuple[Branch, list[Branch]]]`
  - `unfinished()` excludes untried branches.
  - `update_branch(status="untried")` is allowed only on a childless child of a question.
  - `start_branch` under a question reuses an existing child with an equal title; under an
    untried branch it opens that branch.
  - `close_branch` refuses `untried`.
- Tests:
  - `test_offer_creates_question_and_untried_options`
  - `test_offer_needs_two_to_eight`
  - `test_offer_twice_reuses`
  - `test_switch_opens_untried`
  - `test_start_under_question_reuses_option`
  - `test_offer_under_untried_opens_it`
  - `test_path`
  - `test_unfinished_questions_include_parked`
  - `test_unfinished_excludes_untried`
  - `test_untried_only_for_childless_options`
  - `test_migration_keeps_everything`
  - `test_concurrent_migration`
  - `test_peek_old_database`
  - `test_unknown_columns_are_ignored`
- Migration:
  1. On a connection with `PRAGMA foreign_keys=OFF`, run `BEGIN IMMEDIATE`.
  2. Re-read the `sqlite_master` SQL for `branches`. If it doesn't allow `'untried'`:
     - create `branches_new`;
     - copy the rows, with kind `topic`;
     - drop the old table and rename the new one;
     - recreate the index;
     - restore `sqlite_sequence`;
     - run `PRAGMA foreign_key_check`.
  3. Commit.
- Commit: `feat(store): questions, untried options and migration`

### Task 2: The agent's side

**Files:**
- Modify: `src/tangent_mcp/server.py`, `src/tangent_mcp/render.py`,
  `src/tangent_mcp/rules.py`
- Test: `tests/test_server.py`, `tests/test_render.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - tool `offer_options(question, options, parent_id, project)`;
  - `footer(project, current, path)`;
  - `back_line(question, options)`;
  - `questions_text(pairs)`;
  - branch lines for questions start with `question: `.
- Tests:
  - `test_footer_path` (render)
  - `test_footer_path_cut`
  - `test_back_line`
  - `test_offer_options_tool`
  - `test_closing_option_reports_back`
  - `test_status_lists_unfinished_questions`
  - `test_lists_exactly_eight_tools` (renamed)
  - `test_rules_mention_offer_options`
  - Update `test_context_budget`, which must still pass.
- Rules: replace rule 5 with the offer_options rule, and add the "where was I" sentence,
  with the wording from the spec.
- Commit: `feat(server): offer_options, path and unfinished questions`

### Task 3: The map

**Files:**
- Modify: `src/tangent_mcp/ui/tree.py`, `src/tangent_mcp/ui/app.py`,
  `src/tangent_mcp/ui/overview.py`, `README.md`
- Test: `tests/test_ui.py`

**Interfaces:**
- `STATUS_STYLE["untried"] = ("◌", "#9ca3af")`, and `QUESTION_COLOR = "#7c3aed"`.
- `MapNode` gains `kind: str` and `dashed: bool`.
- A question's label starts with "❓" and includes "N of M tried".
- `counts()` includes `untried`.
- The Show filter adds "Untried".
- The summary bar and overview cards show an untried badge only when the count is above 0.
- A question's reading view: the conclusion is labelled "Decided", followed by an Options
  section with status badges and links.
- The edit form offers `untried` only for a child of a question.

**Tests:**
- `test_question_label_counts_tried`
- `test_untried_card_is_dashed_and_grey`
- `test_counts_include_untried`
- `test_question_reading_view`
- `test_question_reading_view_escapes`
- `test_untried_filter`
- `test_untried_status_only_under_question`
- Update existing tests that compare `counts()` output.

**Afterwards:** a browser check with an example question.

**Commit:** `feat(map): questions and untried options`
