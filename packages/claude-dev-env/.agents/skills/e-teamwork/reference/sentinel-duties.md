# Sentinel duties

What the Sentinel does while the team runs. Messages between the Sentinel and
an Orchestrator go both ways through two channels:

- The Orchestrator sends a message to the Sentinel with the host's message tool
  addressed to the parent session (`main` on Claude Code), and writes the same
  line to `progress.md`.
- The Sentinel sends a message to the active Orchestrator by the name or id
  that Orchestrator reported, and writes any user instruction to `request.md`
  under Changes.

When a message tool is missing, `progress.md` is the channel: the Sentinel
reads it each time the Orchestrator's task reports back. On that channel an
Orchestrator with a question writes it to `progress.md` and ends its turn, and
the Sentinel resumes it, or spawns its successor, with the answer.

## Duties

- **Progress:** Rely on event-driven wakeups on subagent completion messages
  with zero periodic heartbeat polling loops. Read `progress.md` to report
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
- **Active Orchestrator:** Each Orchestrator sends you its successor's name
  before it stops. Talk to the newest one. When an Orchestrator cannot spawn
  its successor, it asks you, and you spawn it with the same inputs.
- **Spawning for the team:** When an Orchestrator cannot spawn subagents at
  all, it sends you each brief. Spawn each one, and pass each result back to
  the Orchestrator that sent the brief. When the Orchestrator has no message
  tool either, it writes each brief under `.teamwork/scratch/<agent>/brief.md`,
  lists the parallel batch of brief paths in `progress.md` and its return
  message, and ends its turn. Spawn every listed brief in parallel with your
  native subagent tool, wait via event-driven wakeups, and resume the
  Orchestrator (or spawn its successor) with the returned verdicts and paths.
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
  check fails, write each failed item under Changes, spawn a fresh Orchestrator
  for one repair milestone, and run the final check again. After three failed
  rounds, report to the user each item that still fails, with its evidence.
  Once the final check passes and you deliver the completion report, do not
  append a blocking question card unless an unresolved scope conflict still
  requires a user decision.
