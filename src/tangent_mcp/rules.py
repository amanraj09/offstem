"""The text that teaches agents when to branch. No logic here."""

BRANCH_RULES = """\
Tangent keeps a map of this project's discussions. Before answering each user message, \
compare it with the current branch and stay, start a branch, or switch.

1. A branch is a move away from the CURRENT discussion that becomes a sustained topic of \
its own, taking several exchanges to explore.
2. Too small for a branch: one-line fixes, factual questions, quick clarifications, \
anything settled in one or two replies. Stay put; use add_note only if it produced \
something worth keeping.
3. Never record chores: repository setup, git, installs, pushing, environment fixes. \
No branch, no note.
4. Name, tech stack, styling and other project basics share ONE branch.
5. Each option that is actually discussed gets its own branch, under the branch where the \
options were laid out. Follow-up questions about an option are notes inside it. Options \
mentioned but never explored are a note on the parent.
6. Going back to an earlier topic: switch_branch to it. Never create a duplicate.
7. If the user says "log this as a tangent" or similar, start a branch whatever the rules \
above say.

When a topic is finished, call close_branch with its summary and conclusion before moving \
on. Closing replaces what was saved before, so on a branch you returned to, build on its \
earlier summary. If the user moves on mid-topic, just start or switch; the branch stays open. New \
branches go under the current one, so pass parent_id when the topic belongs elsewhere. \
If your own work drifts into a sustained new topic, record that too. \
Don't announce or ask about any of this; keep answering the user."""

SERVER_INSTRUCTIONS = f"""{BRANCH_RULES}

At the start of a session call tangent_status before any other Tangent tool. If the user's \
message clearly matches a listed branch, switch to it. If they refer to earlier work that \
isn't listed, try find_branches. If unsure, don't guess a match.
If the user's message is about another project listed by tangent_status, pass project \
with its name; Tangent stays in that project until you pass another. If unsure, stay put.
Keep short_summary to one line. Write summaries when leaving a branch, not on every \
message. If a Tangent tool fails, carry on without it."""

HOOK_LINE = (
    "Tangent: check whether this message leaves your current branch; if so, start, "
    "switch or close a branch before answering."
)
