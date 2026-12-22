# agent-map

The big picture of a running agent, above the message box. You see what it is doing, what it adds for you, and how it gets there. You do not need to read the chat.

## What you see

| Row | Content |
| --- | --- |
| 1 | What it is doing now, at most 6 words, as the largest text |
| 2 | The route: three big moves, at most 3 words each, and after them ⚑ what you will have at the end |

The bar over a move has one segment for each of its steps: green is done (✓), bright is under way (▶), faint is planned (○). The bar over ⚑ turns green when every move is done.

A word in front of row 1 says when something is up: **Needs you**, **Stuck**, **Paused**, **Stopped**, **Waiting** or **Done**.

## Press for detail

- **A move** opens its steps, one row each. After the step's name comes a bead for every action, oldest first, so a long row is a lot of work. Planned steps stand in the last row.
- **A bead** opens that action under its row: what it did, its command and the first lines of its result. The other beads fade. The result is two lines at most, a failure shows its reason, and **+N** shows the rest.
- **A step** names its newest parts. A part opens its actions.
- **+3** shows three earlier ones.
- **A count** stands for six or more actions of one kind in a row. It opens them; **−** closes them.
- **9 earlier** stands above the newest steps of a long move, with one mark for each older step. A mark opens its step.
- **⋯** shows the plan, and four more views: Timeline, Places, Scoreboard and Branches. Every mark in them opens its action or its group.
- **Stuck** opens the failing command. **Needs you** opens the full question.
- **✕** folds everything.

| Bead | Meaning |
| --- | --- |
| Gray, magnifier | It read something |
| Amber, pencil | It changed something |
| Blue, triangle | It ran a command |
| Pink, person | A helper worked on it |
| Red, cross | It failed |

Actions of one kind in a row join: the first bead carries the sign and the rest follow without one. A helper always carries its sign. A surface that cannot draw pictures, such as the terminal, gets the same rows with one colored character for each bead.

## Where the content comes from

- Steps come from the agent's task list: `TaskCreate`, `TaskUpdate`, `TodoWrite` or `update_plan`. With no list, the moves are Understand it, Make it and Check it, and they follow the work.
- A small model writes the three rows. It is asked when a request arrives, when the plan changes, when a step finishes, and at most once a minute between those. It stops at 60 calls a session or after 4 misses in a row. Without it the map draws from the plan and the tool calls.
- A label stops at the first file name, path or code word.
- Text that looks like a secret is masked before it is kept, drawn or sent to the model. Results of commands that open secret files are left out in full.

While the map draws, it hides the `session-strip` row so steps show once. That row returns when the agent is idle.

## Turn it on

Install it from this repository's marketplace. The package installer does not add it.

```sh
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install agent-map@claude-dev-env
```

For one session from a checkout:

```sh
claude --plugin-dir packages/agent-map
```

For every session started from a shell, set `CLAUDE_CODE_PLUGIN_DIRS=packages/agent-map`.

## Check it

```sh
claude plugin validate packages/agent-map
claude plugin test packages/agent-map
```

## Files

| File in `hooks/` | Job |
| --- | --- |
| `register.tsx` | The hooks, and when to ask for labels. Everything else is pure |
| `journal.ts`, `steps.ts`, `helpers.ts` | Turn events into steps, actions and helpers |
| `calls.ts`, `places.ts` | Read one tool call: kind, label, place, detail, result |
| `labels.ts`, `pace.ts` | Word the small model's request, clip its answer, limit how often it is asked |
| `moves.ts` | Groups the work into three moves |
| `ribbon.ts` | A move's step rows, a step's parts, and runs of one kind of action |
| `view.ts` | What it is doing, what it adds, the state word, counts |
| `drill.ts` | What each press opens |
| `draw.tsx`, `views.tsx`, `pictures.ts`, `scene.ts` | Draw the map and its views |
| `plain.ts`, `text.ts`, `redact.ts` | Shorten text, drop technical words, mask secrets |
