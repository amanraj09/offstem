# Questions, options and the trail back: design

Status: draft for approval, 2026-12-31.

## Why

The user's own words describe how design discussions go: the agent asks a few questions and
offers some options; the user asks about the details of each option; and once the
discussion has gone deep enough, "I forget where did it start".

Today Tangent loses exactly that starting point:

- When the agent presents options, nothing is recorded unless the agent judges one of them
  worth a branch. The question and any options nobody explored are lost.
- Each tool reply's footer names only the current branch, not how the discussion got there.

## Goals

1. **Options are recorded.** When the agent asks the user to choose between options on a
   real topic, Tangent records the question and every option, including the ones nobody
   explores.
2. **The way back is known.** Tangent always knows the path from the project to the current
   branch, and which questions still have options nobody has tried.
3. **The user can ask.** When the user asks "where was I?", "take me back" or similar, the
   agent answers with the path and the questions that still have untried options.
4. **The map shows it.** Questions and untried options are visibly different from topics.

## Non-goals

- Reminders. The user chose: **the agent says nothing about the trail unless the user asks.**
  Returning from an option is silent in the chat.
- Choosing an option on the user's behalf, or ranking the options.
- Recording trivial choices ("tabs or spaces?"). These stay unrecorded, like one-liners do
  today.

## Anti-goals

- No extra chatter from the agent. The existing rule "Don't announce or ask about any of
  this" stays, with one exception: answering when the user asks where they were.
- No duplicate questions when the agent offers the same options again.
- Existing project databases keep working, including ones opened read-only from another
  project.

## Approaches

- **A. A question is a kind of branch (chosen by the user).** Questions sit in the existing
  tree with a `kind` marker. Untried options are ordinary branches with a new status,
  `untried`. The map, filters, search, editing and deleting work with small changes, and
  the trail is the plain path up the tree.
- **B. A separate list of questions.** This keeps the tree untouched, but the map, the
  trail and search would have to join two kinds of data, and an unexplored option would
  have no card. It is roughly twice the work.

## Design

### Data

- **New column.** `branches` gets `kind TEXT NOT NULL DEFAULT 'topic'`. Its values are
  `topic` and `question`.
  - Existing databases get the column when the store opens normally (`ALTER TABLE` if it is
    missing).
  - A read-only peek at an old database treats a missing column as `topic`.
- **New status.** The statuses become `open`, `parked`, `concluded` and `untried`.
  - `untried` means an option that was offered but never explored.
  - Only children of a question may be `untried`.
- `Branch` gains `kind: str`.
- **Migration (my call, from the builder check).** The existing table's `CHECK` on status
  doesn't allow `untried`, and SQLite can't change a `CHECK` in place. So the first normal
  open of an old database rebuilds `branches`:
  - it creates the new table, copies every row with its id, and swaps the tables;
  - it keeps the `AUTOINCREMENT` counter, and the references from `notes` and `sessions`;
  - it all happens in one write transaction, after checking the table's current schema, so
    two agents opening it at once are safe.
  - A read-only peek never migrates. It treats a missing `kind` as `topic`.
- **Tolerant reading (my call).** From now on, rows are read by named columns, so a column a
  later version adds doesn't crash an earlier one. A status the map doesn't know is shown
  plainly. Versions of Tangent from before this change can't read a migrated database, so
  every agent should use the same version. Today that's a single install.
- **What counts as an option (my call):** every direct child of a question, including one
  the agent started there with a new title. All of them count in "2 of 3 tried", in the
  "Back at question" line, and in the reading view's Options list.

### The agent's side

**New tool `offer_options(question, options, parent_id=None, project=None)`.** This makes
eight tools.

- It creates a question branch under the current branch, or under `parent_id`. Its title is
  the question, cut to one line.
- It creates one `untried` child per option, titled with the option text, cut to one line.
  It takes 2 to 8 options. Fewer or more is a tool error, and nothing is written.
- The question becomes the session's current branch.
- **No duplicates.** If an open or parked question with the same title (ignoring case and
  surrounding spaces) already sits under the same parent:
  - Tangent reuses that question and adds only the options it doesn't already have, again
    ignoring case.
  - It makes that question current.
- It returns the question line and one line per option, each with its id.

**Exploring an option** is `switch_branch` to its id. A switch turns `untried` into `open`,
the same way a switch already reopens closed branches.

- As a safety net: if `start_branch` is called directly under a question with a title equal
  to one of that question's options (ignoring case), Tangent switches to that option
  instead of creating a duplicate.

**Closing an option** works like closing any branch: the session moves to its parent, which
is the question. The tool result adds, for the agent only:

> Back at question b4 "Which database?". Tried: SQLite (concluded). Untried: Postgres,
> Plain files.

**Closing a question** records the decision: its conclusion is what was chosen, and its
status is `concluded` or `parked`. Options that were never tried stay `untried`.

**Footer.** The footer gains a path when the current branch is more than one level below the
project:

```
Tangent · repo · current: "SQLite" (b5, open) · path: Storage › Which database?
```

- The path lists the ancestors' titles below the project root, each cut to 40 characters.
- If there are more than 4 ancestors, it shows the first, "…", and the last 3.
- The whole footer stays within 300 characters.

**`tangent_status`** adds two things:

- the path to the current branch;
- **Unfinished questions:** every open or parked question that still has untried options,
  newest first, at most 10. Each is shown with its id, its status, its title and its
  untried option titles. (The user chose to include parked ones.)

Untried options drop out of the flat "Open and parked branches" list, because they appear
under their question.

**Rules text changes:**

- Rule 5 ("each option that is actually discussed gets its own branch… options mentioned
  but never explored are a note on the parent") is **replaced** by the new rule, so agents
  don't do both.
- *"5. When you ask the user to choose between options on a sustained topic, call
  offer_options with the question and the options, before they choose. Exploring an option
  is switch_branch to it, and follow-ups about it are notes inside it. Trivial choices are
  not recorded."*
- *"If the user asks where they were or to go back, call tangent_status and tell them their
  path and the questions with untried options, then switch if they pick one. That is the
  only time you mention Tangent."*

The token budget test (under 8000 characters for tool schemas plus instructions) must still
pass.

### The map (and overview)

**Cards.**

- A question card starts with "❓", has a purple border (`#7c3aed`), and shows its options'
  progress, for example "2 of 3 tried".
- An untried card has a grey, dashed border (`#9ca3af`) and the badge "◌ untried".

**Counts and filters.**

- The summary bar and overview cards show an "N untried" badge only when N > 0.
- The Show filter gains "Untried".
- Questions count under their own status like any branch.

**Reading view of a question.**

- Its conclusion is labelled **Decided**.
- An **Options** section lists each option with its status badge, as a link.

**Editing.**

- The status choices for a child of a question include `untried`. Other branches don't
  offer it.
- `kind` is not editable.

**Search** matches questions and options like any branch.

### Edge cases

- **Deleting** a question on the map deletes its options and everything under them, as
  deleting any branch does today.
- **The map edits a question's options:** switching an untried option to `open` on the map
  is allowed. Setting `untried` on a branch that has children of its own is refused, with
  the message "It has branches under it, so it has been tried."
- **Closing a question** does not mark which option was chosen. The conclusion text says
  it. (My call.)
- **The footer path is cut from the middle** if the footer would pass 300 characters.
- **The "Back at question" line** appears only when the session actually moves to the
  question, that is when the closed branch was current.
- **The agent offers options while on an untried option:** that option first becomes
  `open`, because it is now being explored, and the new question goes under it.

## Left to the builder

- The exact wording of tool results, apart from the "Back at question" line above.
- Card text layout within the existing 230px cards.
- How the column migration is written, as long as concurrent first opens are safe
  (`ALTER TABLE` inside the existing write transaction; check the column list first).
