# Session spawn format

How an e-teamwork run starts its seats as app sessions (threads) the user can
open and message. [`scripts/session_spawn.py`](../scripts/session_spawn.py)
builds every call and checks the field values; this page explains the shape.

## Seats

| Seat | Runs as | Started by |
|---|---|---|
| Sentinel | The session the user typed in | The user |
| Project Orchestrator | One session, `--role orchestrator`, in the Sentinel's checkout | The Sentinel |
| Worker | One session each, `--role worker`, in its own worktree, owning one branch | The Orchestrator |
| Explorer, Critic, Challenger, Auditor, Verifier-Challenger | Background subagents inside the Orchestrator session | The Orchestrator |
| Success Auditor | A background subagent of the Sentinel | The Sentinel |

The Orchestrator shares the Sentinel's checkout because the ignored
`.teamwork/` folder lives there, and it writes no code.

## The call

On Claude desktop the session-start tool is `mcp__ccd_session__start_session`.
Load it with ToolSearch query `select:mcp__ccd_session__start_session`. Right
before the call, write a bold title line and one sentence on what the session
will do, then pass the `build` output unchanged:

```json
{
  "initiation": "user_asked",
  "title": "<Project> Orchestrator",
  "name": "<project>-orchestrator",
  "context": "fresh",
  "model": "<model id>",
  "effort": "<effort>",
  "use_worktree": false,
  "wake_when_done": true,
  "background": "<goal, decisions so far, the parent, the shared folder, the usage stop, do not wait on the user>",
  "prompt": "<the brief below>"
}
```

- `wake_when_done` continues the parent when the session ends a turn, so
  nothing polls.
- The result returns the session id (`local_...`). Link the session in chat
  as `[title](#local_...)`, and send follow-ups by session id.

## The brief

`build` assembles the `prompt` in this order from the part files that
[Starting seats](team-workflow.md#starting-seats) lists:

1. `Read <absolute path>/worker.md before anything else.`, only when `build`
   got `--worker-md`; without it the brief starts at the `Goal:` line.
2. `Goal:` one sentence.
3. The DeepStack lines: `SCOPE (role):`, `EXAMPLES (illustration only):`,
   `ZOOM-IN BLOCKER:`.
4. The files to read in order: `team-workflow.md`, then `request.md`,
   `ENV_QUIRKS.md`, and `progress.md` under `<working directory>/.teamwork/`,
   then the extra reads (the quoted context file, prior work).
5. The state the parent verified, with SHAs.
6. How the team runs here (Orchestrator: the Worker cap, which Workers start
   now with their first proof and finish line, which wait) or the Worker's
   track (branch, owned files, first proof, finish line).
7. How to start Workers with the same script, and where each seat logs
   progress, by absolute path.
8. The user's hard limits, quoted word for word. `build` adds a line telling
   the session never to call a question tool or a title rename tool, and to
   make any choice it can undo and report it.
9. Done for the first turn, then the 40-line report (`Verdict`,
   `Changed files`, `Commands run / Receipt SHA`, `Open risks`), and to act on
   each completion note without polling.

The Orchestrator's first-turn report names each Worker as a linked session
with its handle and owned branch, for example
`[<Project>: <track>](#local_...)` (`<handle>`) owning `<branch>`.

## Fallback

On a host with no session-start tool, or when the tool refuses, start the same
seat as a background subagent with the brief that
`session_spawn.py brief <call.json>` prints: the `worker.md` line first when
the `prompt` starts with one, then the `background` text, then the rest of the
`prompt`. When an
Orchestrator can start neither, it saves each seat's `build` output to
`.teamwork/scratch/<agent>/call.json`, lists the paths in `progress.md` and in
its end-of-turn message, and ends its turn; the Sentinel starts them.
