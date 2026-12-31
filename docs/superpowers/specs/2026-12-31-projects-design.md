# Projects: overview and per-project branches — design

Approved in conversation on 2026-12-31 ("write up design and implement").

## Why

The user works on several projects at once, often in several agent chats, and sometimes
talks about another project inside one chat. Two things go wrong:

- They lose track of where each project stands. Nothing shows all projects together.
- A chat records everything into the project its folder belongs to. If project B comes up
  in project A's chat, B's branches land in A's map, under whatever A branch was current,
  and A's "current branch" becomes a B topic.

## Goals

1. **One overview of all projects.** `tangent ui` with no folder opens a page with one card
   per project, most recently discussed first, refreshed live like the map.
2. **Separate projects inside one chat.** The agent says which project a branch belongs to,
   and each project keeps its own map and its own "where you are".

## Non-goals

- Decisions and the trail back to the starting question. Those are the next piece of work.
- Moving branches between projects on the map.
- Syncing projects across machines.

## Anti-goals

- Tangent must never write into a folder the user hasn't set up. A guessed project name
  can't create a database somewhere new.
- A chat that never mentions another project behaves exactly as it does today, apart from
  the footer naming the project.

## Approaches

- **A. A project list in the home folder (chosen).** `~/.tangent/projects.json` lists every
  set-up project's folder. The overview reads it, and the server uses it to find a project
  by name. It is cheap, and nothing moves: each project's data stays in its own `.tangent/`.
- **B. One central database for all projects.** It would make the overview trivial, but it
  moves data out of projects, breaks the existing "data lives with the project" promise,
  and needs a migration.
- **C. Scan the disk for `.tangent/` folders.** No list to keep, but slow, and it can't know
  where to look.

## Design

### The project list

- File: `~/.tangent/projects.json`, shaped `{"projects": ["/abs/path", ...]}`.
- A folder joins the list when:
  - `tangent init` runs there;
  - an agent's chat first uses it;
  - `tangent ui <folder>` opens it.
- Writes go to a temporary file and are then swapped in, so a crash can't leave half a
  file. Two writers at once may drop an entry; that heals itself the next time the project
  is used. A damaged or missing file reads as an empty list.
- **Names:** each project is named by its folder name. When two listed folders share a
  name, both get their parent folder in front (`work/api`, `personal/api`).
- A listed folder whose `.tangent/tangent.db` no longer exists is shown as missing. Agents
  can't use it, and the overview offers to remove it from the list.

### Per-project branches in one chat

- Every tool takes an optional `project`, which is a name from the list.
  - Passing it makes that project the chat's **active project** until another is passed.
  - Without it, the call uses the active project, which is first the chat's own project,
    found as today.
- Each project keeps its own session row and its own current branch, so a chat's place in
  A is kept while it works in B.
- An unknown or missing project name is a tool error. The error lists the known names and
  changes nothing.
- Every result's footer names the project:
  `Tangent · repo · current: "Caching" (b1, open)`.
- `tangent_status` adds the other listed projects, at most 10 and most recent first, one
  line each with the name only. It adds nothing when there is only one project.
- Rules text for agents: *"If the user's message is about another project listed by
  tangent_status, pass project with its name; Tangent stays in that project until you pass
  another. If unsure, stay in the current project."*

### The overview page

- `tangent ui` with no folder opens the overview. `tangent ui <folder>` opens that project's
  map directly, as today.
- Each card shows:
  - the project name and folder;
  - when it was last discussed (the newest of: a branch change, a note, an agent's session
    activity), shown as "5 min ago", "yesterday", or a date;
  - 📍 where you are now;
  - counts of open, parked and concluded branches;
  - up to 3 most recently updated open branches.
- Clicking a card opens that project's map. The map gets a "← All projects" link.
- The chosen project travels in the page address (`?project=<name>`), so refresh and the
  back button work. Only names on the list are accepted.
- Empty list: "No projects yet. Run `tangent init` in a project folder."
- Missing project: a greyed card saying where it was expected, with "Remove from list".
- All agent-written text is escaped, as on the map.

## Left to the builder

- Exact wording of relative times.
- The module layout, as long as the list logic is plain Python with no Streamlit, so it
  can be tested directly.
