# Offstem

Keep track of where your AI agent discussions branch.

When you brainstorm with an AI coding agent, one discussion splits into many. You weigh
options, dig into one, and a question there opens another. Offstem records those branches
as they happen, with what each one explored, what was decided and what is still open, and
shows them as a map:

```
Storage for the notes app      [open]
├── Option: SQLite             [concluded]  one file, several writers are fine
├── Option: JSON files         [concluded]  rejected, merge conflicts
└── Option: shared server      [parked]     maybe later, for teams
```

One map covers a whole project, across sessions and across agents. Say "back to the
shared server idea" next week, in a different agent, and it can pick up that branch.

Offstem works with agents that support MCP, such as Claude Code, Cursor, Codex and
Windsurf. Everything stays on your computer.

## Set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/).

**1. Connect your agent** (once). For Claude Code:

```bash
claude mcp add --scope user offstem -- uvx --from git+https://github.com/amanraj09/offstem offstem serve
```

For Cursor (`~/.cursor/mcp.json`) and Windsurf (`~/.codeium/windsurf/mcp_config.json`):

```json
{
  "mcpServers": {
    "offstem": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/amanraj09/offstem", "offstem", "serve"]
    }
  }
}
```

For Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.offstem]
command = "uvx"
args = ["--from", "git+https://github.com/amanraj09/offstem", "offstem", "serve"]
```

**2. Set up a project** (recommended). In the project's folder:

```bash
uvx --from git+https://github.com/amanraj09/offstem offstem init
```

This adds the branching rules to `AGENTS.md`, `CLAUDE.md` or your Cursor rules, whichever
exist, which helps agents keep following them in long sessions. In Claude Code,
`offstem init --claude-hook` also adds a one-line reminder to every message.

In a git repository Offstem works without this step. In any other folder it's required.

**3. Talk to your agent as usual.** It records branches by itself. To force one, say "log
this as a tangent" or "offstem this".

## See your projects

```bash
uvx --from 'offstem[ui] @ git+https://github.com/amanraj09/offstem' offstem ui
```

This opens an overview of every project Offstem knows, most recently discussed first, with
where you are in each. Click one to open its map. To open one project's map directly, add
its folder: `offstem ui ~/code/my-app`.

On a map, click a branch to read it, and press Edit to change it. New branches appear
within a few seconds.

## Options and "where was I?"

When the agent asks you to choose between options, Offstem records the question and every
option. Options nobody has explored stay *untried*, and appear as faded, dashed cards on the
map. The agent says nothing about this while you talk. Ask "where was I?" or "take me back"
at any time, and it tells you the path you took and which questions still have untried
options.

## Several projects in one chat

If you talk about another project in the middle of a chat, the agent records those
branches in that project's map, as long as Offstem knows the project (it's on the
overview). Each project keeps its own place, so the chat picks up where it was when you
come back. Say "this is about my-app" if the agent puts something in the wrong project.

## Good to know

- **Agents miss things.** The agent decides what counts as a branch, so it will sometimes
  skip one or record one you didn't want. You can fix or delete branches on the map.
- **It uses some tokens.** Offstem makes no AI calls of its own. Its tools and
  instructions add roughly 900 tokens to a session, the rules file adds a few hundred, and
  each recorded branch adds a little more.
- **Where data lives.** In `.offstem/offstem.db` in your project, which git ignores.
  Delete the `.offstem` folder to start over. The list of your projects is in
  `~/.offstem/projects.json`.
- **Which project?** The top folder of the git repository the agent is working in. If an
  agent picks the wrong one, set `OFFSTEM_PROJECT` to the right folder in its MCP config.
- **Git worktrees** each have their own map.

## Upgrading

Offstem used to be called Tangent. Projects set up then keep working: their data stays in
`.tangent`, and your project list is read from `~/.tangent` until Offstem next saves it. To
switch an agent over, remove its `tangent` MCP server, add `offstem` as shown above, and run
`offstem init` again in each project: it replaces Tangent's rules and hook with Offstem's.

After upgrading Offstem, restart any open agent chats and any map page (`offstem ui`). A
new version may update a project's database, and a chat still running the old version
can't read it afterwards.

## Develop

```bash
uv sync --all-extras
uv run pytest
```

MIT licensed. The design is in [docs/superpowers/specs](docs/superpowers/specs).
