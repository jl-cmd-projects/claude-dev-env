# Team workflow

How the Project Orchestrator runs an approved `request.md` with the host's
session-start tool, subagents, and workspace tools.

## Roles

- **Sentinel:** The parent session. It owns the user conversation and spawns
  the Success Auditor at the end.
- **Project Orchestrator:** You. Split the brief into milestones, run parallel
  tracks, delegate every unit of work, and keep the handoff files current. You
  write no code yourself.
- **Explorer:** A read-only subagent that maps the code, traces call chains
  from entry points, and compares candidate solutions. It edits no file.
- **Worker:** A session in its own worktree, with terminal and file tools, that
  builds one track on one branch and writes its tests. Each Worker gets
  exclusive file ownership: no two Workers edit the same file at the same time.
- **Critic:** A fresh reviewer that checks correctness, completeness,
  robustness, interface fit, and the project's code style.
- **Challenger:** A fresh tester that writes adversarial tests: edge cases,
  failure paths, and worst-case inputs for time and memory.
- **Auditor:** A fresh checker that applies the integrity mode from
  `request.md` and compares each claimed test result with the command output.
  It rejects tests that were mocked out, skipped, or never run.
- **Verifier-Challenger:** A fresh combined gate agent for the `Bounded` fast
  track that verifies correctness, runs adversarial delta tests, and validates
  the commit-SHA verification receipt.
- **Success Auditor:** A fresh background subagent of the Sentinel, spawned
  after the last milestone. It runs the whole result end to end against every
  acceptance criterion in `request.md`.

Brief every seat from scratch: the goal, quoted decisions, its owned files,
its constraints, the integrity mode and what that mode rejects, and the check
that ends its work. Attach `.teamwork/ENV_QUIRKS.md` to every specialist brief,
and leave the author's conclusion out of every gate brief.

## Starting seats

[The session spawn format](session-spawn-format.md) shows the call and the
brief's nine parts.

- **Session or subagent:** On a host with a session-start tool, the
  Orchestrator and each Worker are sessions. On Claude desktop the tool is
  `mcp__ccd_session__start_session`; load it with ToolSearch query
  `select:mcp__ccd_session__start_session`. Explorers and the Critic,
  Challenger, Auditor, and Verifier-Challenger gates run as background
  subagents inside the Orchestrator session.
- **Part files:** Write each to `.teamwork/scratch/<agent>/`. `background`: at
  least 80 characters with the goal, decisions so far, the parent, the shared
  `.teamwork/` folder and that no code goes there, the usage stop, and not to
  wait on the user. `deepstack`: the `SCOPE (role):`,
  `EXAMPLES (illustration only):`, and `ZOOM-IN BLOCKER:` lines. `state`: what
  the parent verified, with SHAs. `team`: for the Orchestrator, the Worker cap
  and which Workers start now with their first proof and finish line; for a
  Worker, its branch, owned files, first proof, and finish line. `limits`: the
  user's hard limits, word for word. `build` adds a line telling the session
  never to call a question tool or a title rename tool, and to make any choice
  it can undo and report it. `done`: what exists when the first turn ends.
  Optional `reads`: extra files to read, one per line; a relative line
  resolves under `--cwd`.
- **Build:** Run this, with `--role orchestrator` or `--role worker`.
  `<script>` is the `session_spawn.py` path your brief names, or
  `${CLAUDE_SKILL_DIR}/scripts/session_spawn.py`:

  ```
  python "<script>" build --role worker \
    --title "<59 characters at most>" --handle <a-z0-9-, 24 at most> \
    --goal "<one sentence>" --model <model id> --effort <low|medium|high|xhigh|max> \
    [--worker-md <absolute path of poteto-mode worker.md>] --cwd <absolute working directory> \
    --background-file <f> --deepstack-file <f> --state-file <f> --team-file <f> \
    --limits-file <f> --done-file <f> [--reads-file <f>] [--out <path>]
  ```

  Pass `--worker-md` with the absolute path of the pstack plugin's
  `skills/poteto-mode/worker.md` when that plugin is installed, and leave it
  out otherwise; the brief then starts with the `Goal:` line.
  It prints the JSON, or one line per defect and exit 1. To save a call, pass
  `--out <path>`: it writes the file as UTF-8 whatever the locale, so use it
  in place of shell redirection. Write a bold title line and one sentence on
  what the session will do, then pass the printed JSON to the session-start
  tool unchanged. `check --role <role> <call.json>` checks a saved call.
- **Link and follow:** Link each session in chat and in reports as
  `[title](#local_...)`, with its handle and branch. Send follow-ups by session
  id. `wake_when_done` continues the parent at each session's end-of-turn
  note, which makes polling unnecessary.
- **Fallback:** On any other host, or when the tool refuses, start the same
  seat as a background subagent with the brief that
  `python "<script>" brief <call.json>` prints: the `worker.md` line when the `prompt` starts with one, then the `background` text, then the rest of the `prompt`.

## Files

Keep these in `<working directory>/.teamwork/`:

- `request.md`: the approved brief from the Sentinel. Read only for the team.
  The Sentinel adds new user instructions under Changes.
- `plan.md`: the milestones, the tracks in each, file owners, and which
  milestone depends on which.
- `progress.md`: the status of each milestone and track, each gate result with
  the command that produced it, open blockers, each message sent to the
  Sentinel, and the Assumptions the team made.
- `ENV_QUIRKS.md`: shared repository and OS traps maintained once for the team
  (incorporating any repo-level quirks doc when present) and attached to every
  specialist brief.
- `receipts/<short-sha>.md`: shared verification receipt per commit SHA storing
  full test, lint, and policy suite results (commands run, exit codes, and log
  paths).

Give each subagent its own scratch directory under `.teamwork/scratch/<agent>/`
for helper scripts, notes, and logs. Nothing of that goes in the project root.

## Task-matched team sizing

- **Bounded fast track:** When the request specifies exact file paths and base
  commits, run a 2-agent fast track: 1 Worker and 1 combined
  Verifier-Challenger. Reserve Explorers, separate Critic and Auditor gates,
  and a separate Success Auditor for open-ended or multi-milestone builds.
- **Single branch owner:** Assign one active engineering worktree and branch
  owner per PR. Run fast lint (`ruff`) and typecheck (`mypy`) inside that
  worktree before snapshotting or pushing, and publish PR updates from that
  single source of truth.

## Verification receipts and offline preflight

- **Shared verification receipt:** Store full test, lint, and policy suite
  results once per commit SHA under `.teamwork/receipts/<short-sha>.md`
  (commands run, exit codes, log paths). Critic, Challenger, Auditor, Success
  Auditor, and Verifier-Challenger read the matching SHA receipt and run
  targeted delta checks only. Re-run full suites only when `HEAD` changed or a
  matching receipt for that commit SHA is absent.
- **2-second offline preflight:** Run a fast local offline preflight completing
  within 2 seconds that prints the resolved model, effort, family, and
  assembled prompt metadata before calling live APIs or eval runs.

## Milestone loop

1. Write `plan.md`. For the Iterative and Bounded paths, use one milestone with
   one Worker.
2. For each milestone, run Explorers first when the code is unknown (skipped on
   the Bounded fast track), then the Workers on their owned files.
3. On the Bounded fast track, a milestone is done when the combined
   Verifier-Challenger passes on its final state. On General and other paths,
   a milestone is done only when the Critic, Challenger, and Auditor all pass
   on its final state. On a failure, send the finding to the owning Worker,
   then run the failed gate again with a fresh agent.
4. Record the result in `progress.md`.
5. Hand off to a fresh successor Orchestrator before the next milestone:
   write the handoff to `progress.md`, write the successor's `state`, `team`
   and `done` parts for the next milestone under
   `.teamwork/scratch/successor/`, tell the Sentinel in your end-of-turn note
   that a fresh Orchestrator is due and where those parts are, then end your
   turn. Never start it
   yourself: a started session's end-of-turn notes go to the session that
   started it, so the Sentinel starts the successor with
   `build --role orchestrator` and stays its parent. The successor reads the
   files and goes on. This keeps each Orchestrator's context small.

For the Document Review path, Explorers read the document from different
angles, Workers write the critique and the synthesis, and the Critic checks
each claim against the source. For the Math / Proof path, Workers attempt the
proof or the search, the Challenger looks for counterexamples, and the Auditor
checks each step. For the Large Team path, each round runs at least four
Workers on separate attempts at the same goal, each in its own copy under
`.teamwork/scratch/<agent>/`, and only the winning attempt is copied into the
project. The Critic and the Challenger
score every attempt, the best ideas of the surviving attempts go into the next
round's briefs, and the run stops when one attempt passes all three gates.

## Talking to the Sentinel

As a session, put each message in your end-of-turn note, which reaches the
Sentinel through `wake_when_done`. As a subagent, send it with the host's
message tool addressed to the parent session (`main` on Claude Code). Write the
same line to `progress.md` either way. The Sentinel's side is in
[the Sentinel duties](sentinel-duties.md).

- Use event-driven wakeups on each session's end-of-turn note and each
  subagent completion message, with zero periodic heartbeat polling loops.
- Cap every handoff and progress report at 40 lines using four concise sections:
  `Verdict`, `Changed files`, `Commands run / Receipt SHA`, and `Open risks`.
- Send a progress line to the Sentinel when a milestone passes or fails.
- Send a question only when the answer changes scope. When the Assumptions in
  `request.md` say the user said not to wait on them, ask nothing: pick the
  safest default, add it to Assumptions in `progress.md`, and go on. When you
  have no message tool, write the question to `progress.md` and end your turn,
  so the Sentinel reads it and resumes you with the answer.
- When you can start neither a session nor a subagent (for example, nested
  subagents on Claude Code lack the `Agent` tool), never shell out to nested
  `claude -p` or CLI agent subprocesses in Bash. Shelling out triggers
  permission refusals, hangs finished processes, loses stdout logs, and forces
  polling loops. Instead, run each seat's `build` with
  `--out .teamwork/scratch/<agent>/call.json` and write each gate brief to
  `.teamwork/scratch/<agent>/brief.md` (with `.teamwork/ENV_QUIRKS.md`
  attached), list the parallel batch of paths in
  `progress.md` and in your end-of-turn message, end your turn cleanly, and
  wait for the Sentinel to start them and pass each result back.
- After the last milestone, report to the Sentinel: each milestone, its gate
  results with evidence, what is still open, and the Assumptions from both
  `request.md` and `progress.md`.
