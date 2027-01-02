# Session spawn format

How an e-teamwork run starts its seats as app sessions the user can open and message.
[`scripts/session_spawn.py`](../scripts/session_spawn.py) builds and checks every call from the part files [Starting seats](team-workflow.md#starting-seats) lists. This page shows what comes out.

## Seats

| Seat | Runs as | Started by |
|---|---|---|
| Sentinel | The session the user typed in | The user |
| Project Orchestrator | One session, `--role orchestrator`, in the Sentinel's checkout, where the ignored `.teamwork/` folder lives. It writes no code. | The Sentinel |
| Worker | One session each, `--role worker`, in its own worktree, owning one branch | The Orchestrator |
| Explorer, Critic, Challenger, Auditor, Verifier-Challenger | Background subagents inside the Orchestrator session | The Orchestrator |
| Success Auditor | A background subagent of the Sentinel | The Sentinel |

## The call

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

`use_worktree` is true for a Worker. `wake_when_done` continues the parent when the session ends a turn, so nothing polls.
The tool returns the session id (`local_...`) that links and follow-ups use.

## The brief

| Part | Holds | Comes from |
|---|---|---|
| 1 | `Read <absolute path>/worker.md before anything else.` | `--worker-md`, left out without it |
| 2 | `Goal:` and one sentence | `--goal` |
| 3 | `SCOPE (role):`, `EXAMPLES (illustration only):`, `ZOOM-IN BLOCKER:` | `deepstack` file |
| 4 | Files to read in order: `team-workflow.md`, then `request.md`, `ENV_QUIRKS.md`, and `progress.md` under `<working directory>/.teamwork/`, then the extra reads | `build`, and the `reads` file |
| 5 | The state the parent verified, with SHAs | `state` file |
| 6 | Orchestrator: the Worker cap, which Workers start now with their first proof and finish line, and which wait. Worker: branch, owned files, first proof, finish line. | `team` file |
| 7 | How to start Workers with the same script, and the absolute path of the progress log | `build` |
| 8 | The user's hard limits, word for word, then a line that bans question and title rename tools and says to make any choice it can undo and report it | `limits` file, and `build` |
| 9 | What exists when the first turn ends, then the 40-line report (`Verdict`, `Changed files`, `Commands run / Receipt SHA`, `Open risks`), and a line to act on each completion note without polling | `done` file, and `build` |
| 10 | `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md` | `build` (enforced by `check`) |

The Orchestrator's first report names each Worker as a linked session with its handle and branch, for example `[<Project>: <track>](#local_...)` (`<handle>`) owning `<branch>`.

## Fallback

On a host with no session-start tool, or when the tool refuses, `session_spawn.py brief <call.json>` prints the same brief for a background subagent, with the `background` text after the `worker.md` line.
When an Orchestrator can start neither, it runs each seat's `build` with `--out .teamwork/scratch/<agent>/call.json`, lists the paths in `progress.md` and in its end-of-turn message, and ends its turn. The Sentinel starts them.
