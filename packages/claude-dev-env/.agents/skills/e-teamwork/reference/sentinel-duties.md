# Sentinel duties

What the Sentinel does while the team runs. Messages between the Sentinel and
an Orchestrator go both ways through two channels:

- An Orchestrator session puts each message in its end-of-turn note, which
  continues the Sentinel through `wake_when_done`. An Orchestrator subagent
  sends it with the host's message tool addressed to the parent session
  (`main` on Claude Code). Either writes the same line to `progress.md`.
- The Sentinel sends a message to the active Orchestrator by the session id
  (or subagent name) that Orchestrator reported, and writes any user
  instruction to `request.md` under Changes.

## Starting seats

[The session spawn format](session-spawn-format.md) shows the call and the
brief's nine parts.

- **Session or subagent:** On a host with a session-start tool, start the
  Orchestrator as a session. On Claude desktop the tool is
  `mcp__ccd_session__start_session`; load it with ToolSearch query
  `select:mcp__ccd_session__start_session`. The Success Auditor stays a
  background subagent of the Sentinel.
- **Build:** Run
  `python "${CLAUDE_SKILL_DIR}/scripts/session_spawn.py" build --role orchestrator ...`
  with the part files from
  [Starting seats](team-workflow.md#starting-seats). Pass the printed JSON to
  the session-start tool unchanged. Save the call with `--out <path>`,
  which writes UTF-8 whatever the locale.
- **Link and follow:** Link each session as `[title](#local_...)` in chat.
  Send follow-ups by session id. Each session's end-of-turn note makes
  polling unnecessary.
- **Fallback:** On any other host, or when the tool refuses, start the seat as
  a background subagent with the brief that
  `session_spawn.py brief <call.json>` prints: the `worker.md` line when the `prompt` starts with one, then the `background` text, then the rest of the `prompt`.

When a message tool is missing, `progress.md` is the channel: the Sentinel
reads it each time the Orchestrator's task reports back. On that channel an
Orchestrator with a question writes it to `progress.md` and ends its turn, and
the Sentinel resumes it, or spawns its successor, with the answer.

## Duties

- **Progress:** Rely on event-driven wakeups on each session's end-of-turn
  note and each subagent completion message, with zero periodic heartbeat
  polling loops. Read `progress.md` to report
  milestone updates to the user, and answer status questions from that file.
  Cap every handoff, progress report, and final completion report at 40 lines
  with four sections: `Verdict`, `Changed files`, `Commands run / Receipt SHA`
  (including the `.teamwork/receipts/<short-sha>.md` path), and `Open risks`.
- **Branch ownership:** Keep one active engineering worktree and branch owner
  per PR. Ensure `ruff` and `mypy` pass inside that worktree before
  snapshotting or pushing, and publish PR updates from that single source of
  truth.
- **Questions:** Pass an Orchestrator question to the user only when the answer
  changes scope. Pass the answer back to the active Orchestrator.
- **Active Orchestrator:** When an Orchestrator's end-of-turn note says a
  fresh Orchestrator is due, start it with `build --role orchestrator`, the
  `state`, `team` and `done` parts that note names, the first start's other
  inputs, and `plan.md` in its reads file, so you stay its parent and its
  notes reach you, then talk to the newest one.
- **Starting for the team:** When an Orchestrator can start neither a session
  nor a subagent, it builds each seat's call with
  `--out .teamwork/scratch/<agent>/call.json` and saves each gate brief under
  `.teamwork/scratch/<agent>/brief.md`, lists the parallel batch of paths in
  `progress.md` and its end-of-turn message, and ends its turn. Pass each
  `call.json` to the session-start tool unchanged, or on the fallback path
  pass the brief that `session_spawn.py brief <call.json>` prints to a
  background subagent. Spawn every listed brief in
  parallel with your native subagent tool, wait via event-driven wakeups, and
  resume the Orchestrator (or start its successor) with the returned verdicts
  and paths.
- **Steering:** Write a new user instruction into `request.md` under Changes,
  then tell the active Orchestrator to read it again. Only the Sentinel writes
  to `request.md`, and only under Changes.
- **Finish:** When the Orchestrator reports the last milestone done, spawn the
  Success Auditor. The Success Auditor passes before you tell the user the
  work is done. On the `Bounded` fast track, the combined Verifier-Challenger
  gate serves as the final check; on all paths, gate agents read the matching
  `.teamwork/receipts/<short-sha>.md` receipt and run targeted delta checks
  only when `HEAD` matches; full suites re-run when `HEAD` changed or the
  matching receipt is absent. When the final
  check fails, write each failed item under Changes, start a fresh Orchestrator
  for one repair milestone, and run the final check again. After three failed
  rounds, report to the user each item that still fails, with its evidence.
  Once the final check passes and you deliver the completion report, do not
  append a blocking question card unless an unresolved scope conflict still
  requires a user decision.
