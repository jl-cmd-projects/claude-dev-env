# Lean session plugins

`lean-compaction` and `lean-start` make each Claude Code request smaller. After a compaction, `lean-compaction` sends each earlier skill's name and file in place of its text. `lean-start` holds rarely used tools behind `ToolSearch`, shortens long skill descriptions and drops repeated rule sections.

## Sub-features

- `compact-pointers` saves each earlier skill's text to a file and lists it after a compaction.
- `compact-resume` keeps that list after a resume and another compaction.
- `start-tools` holds rarely used tools behind `ToolSearch`.
- `start-listing` cuts a long skill description to its opening words.
- `start-rules` drops an `In Plain Words` section and keeps the rule above it.

## How to get to it (user POV)

- Install either plugin with `claude plugin install <name>@claude-dev-env`, then start a session.
- Type `/compact`, or work until Claude Code compacts the session itself.
- Resume a compacted session with `claude --resume <id>`.

## Driving it with verify-session-plugins

Preconditions:

- `node` and `claude` are on `PATH`. On Windows `claude` must be the native `claude.exe`, because the driver starts it without a shell. No sign-in is needed, and a run uses no plan quota.
- `node .agents/skills/verify/scripts/verify-session-plugins.mjs doctor` prints `Doctor command: ready`.

- **Run both plugins.** Run `node .agents/skills/verify/scripts/verify-session-plugins.mjs run` from the repository root. It drives one session without the plugins and one with them: load two skills, compact, work, compact, work, exit, resume, compact, work, search for a held-back tool. Exit code `0`, and the output ends with `11/11 checks passed` and an `Evidence:` path.
- **Read `compact-pointers` and `compact-resume`.** The four `lean-compaction` lines are `PASS`. They read every request after the first compaction. In `lean-requests.json`, each names `earlier-skills/alpha.md` and `earlier-skills/beta.md` and holds no `Alpha rule line`. In `plain-requests.json`, each holds that text.
- **Read `start-tools`, `start-listing` and `start-rules`.** The five `lean-start` lines are `PASS`. They read every request in both files.
- **Check isolation and the request count.** Both `both` lines are `PASS`, and `Characters sent` is lower with the plugins.
- **Run the plugin tests.** Run `claude plugin test packages/lean-compaction` and `claude plugin test packages/lean-start`. Each prints `0 fail`.
- **Proof.** Keep the printed evidence folder. It holds every request from both sessions and `checks.json`. The driver removes its own project and configuration folders.

## Gotchas

- The stand-in server answers with fixed text and one fixed `ToolSearch` call. It proves what Claude Code sends, and it cannot show whether a model follows a skill or fetches a tool.
- A headless session against the stand-in gets no scratchpad, so the driver loads a small helper plugin that names one. Without a scratchpad, `lean-compaction` keeps the full text.
- Claude Code reads rule files from every parent folder. The driver excludes the ones in the user's home, and the isolation check fails if a session loads any other one. When it fails, delete the evidence folder, because it can hold private rules.
- `Characters sent` measures size. Plan usage also depends on prompt caching and on extra trips to reread a skill, so read it from live session logs.
- `ToolSearch` finds the tools that `lean-start` holds back, but Claude Code does not list their names until the first `ToolSearch` call. An agent cannot see before that call that `Workflow` or `ScheduleWakeup` exists.
- The desktop app's browser tools are absent in a headless session. The driver checks `Workflow` in their place.
- One compaction after a resume can pass while the next one loses every skill. Keep both compactions before the resume.
