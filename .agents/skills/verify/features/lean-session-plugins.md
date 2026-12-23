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

- `node` and `claude` are on `PATH`. No sign-in is needed, and a run uses no plan quota.
- `node .agents/skills/verify/scripts/verify-session-plugins.mjs doctor` prints `Doctor command: ready`.

- **Run both plugins.** Run `node .agents/skills/verify/scripts/verify-session-plugins.mjs run` from the repository root. It drives one session without the plugins and one with them: load two skills, compact, work, compact, work, exit, resume, compact, work. Exit code `0`, and the output ends with `9/9 checks passed` and an `Evidence:` path.
- **Read `compact-pointers` and `compact-resume`.** The four `lean-compaction` lines are `PASS`. In `lean-requests.json`, the last request names `earlier-skills/alpha.md` and `earlier-skills/beta.md` and holds no `Alpha rule line`. In `plain-requests.json`, the last request holds that text.
- **Read `start-tools`, `start-listing` and `start-rules`.** The four `lean-start` lines are `PASS`. Compare the first request in each file.
- **Check the request count.** The `both` line is `PASS`, and `Characters sent` is lower with the plugins.
- **Run the plugin tests.** Run `claude plugin test packages/lean-compaction` and `claude plugin test packages/lean-start`. Each prints `0 fail`.
- **Proof.** Keep the printed evidence folder. It holds every request from both sessions and `checks.json`. The driver removes its own project and configuration folders.

## Gotchas

- The stand-in server answers `ok` to every prompt. It proves what Claude Code sends, and it cannot show whether a model follows a skill or fetches a tool.
- A headless session against the stand-in gets no scratchpad, so the driver loads a small helper plugin that names one. Without a scratchpad, `lean-compaction` keeps the full text.
- `Characters sent` measures size. Plan usage also depends on prompt caching and on extra trips to reread a skill, so read it from live session logs.
- The desktop app's browser tools are absent in a headless session. The driver checks `Workflow` in their place.
- One compaction after a resume can pass while the next one loses every skill. Keep both compactions before the resume.
