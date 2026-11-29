Back to the [rules index](../../rules/index.md).

# Features start with an eval

## In brief

The DeepStack reproducible-check leaf calls this guide when the work is a new feature or a change in behavior. Only the forced position as the very first action is retired. A reproducible, re-runnable check is still required before any done claim. Red before the fix, the wrong twin fails, and undo fails again. Build the feature against that eval. When the work touches an existing feature with no eval, start a separate session to build that eval in parallel. An Agent-tool subagent does not count. You own its result.

An eval is for a change to agent behavior: a feature that changes a file agents read or load. A feature in plain code is measured by its tests.

**Enforcement:** none. The agent applies it.

**When this applies:** A user asks for a new feature or a change in behavior that changes an agent surface, in any project.

## What counts

A feature is behavior a user or a caller can see that did not exist before, or that now works differently: a command, a flag, a page, an endpoint, a hook, a rule, a skill, a report, or an integration. A bug fix that restores intended behavior, a rename, a refactor, a docs edit, a question, a test run, and speed work that leaves the output the same are not features.

An agent surface is a file agents read as instructions or load as settings: a `SKILL.md`, `AGENTS.md`, `CLAUDE.md`, `CLAUDE.local.md`, `copilot-instructions.md`, `hooks.json`, `.mcp.json` or `settings*.json` file, or a file under a `skills`, `rules`, `agents`, `commands`, `system-prompts` or `output-styles` folder. Names match in any case, so `Skills/x/skill.md` counts. A feature that changes one owes an eval. Another feature owes its tests.

An eval is three things for one feature: a set of input cases with their expected results, a runner that drives the feature through the entry point its users call, and a grader that scores each output. A test suite counts when it does all three for that feature.

## Rule

For a feature that changes an agent surface:

1. Find or build the feature's eval before the change: its cases with their expected results, a runner, and a grader. The `build-eval` skill can help design one. A reproducible, re-runnable check is still required before any done claim. Red before the fix, the wrong twin fails, and undo fails again. Only the forced position as the very first action is retired.
2. Run the existing-work search from [`explore-thoroughly.md`](explore-thoroughly.md) next. Look for cases, graders, and runners that exist.
3. Ask the user to approve the inputs and the grading method, and to approve the cost before the first paid run. Ask through the session's question tool. Where the host says to keep working while a question waits, continue on the option you recommended and change course if the answer differs.
4. Run the eval before the change to get a baseline, build the feature, and run it again.
5. Give the pull request an "Eval" section. Name the cases and the grader, give the command that runs the eval in backticks, and quote the baseline and the result.

## An existing feature with no eval

When your work touches an existing feature, look for its eval. When it has none, start a separate session that builds it, and keep doing your own work while that session runs. Your own feature still starts with its own eval.

- In a Claude project thread, call `send_message` with the coordinator's session id from `get_channel_session_id`, and ask it to start a thread for the eval. A thread session has no `start_thread_session`, so the coordinator starts that thread.
- In a project's coordinator session, call `start_thread_session` with the brief.
- In a command-line session, start a headless session through the account broker: `python ~/.claude/scripts/account_broker.py run --product claude --report <report.json> -- claude -p "<brief>" --model <model> --effort <level>`.

The brief names the feature, its entry point, and the cases and grader the eval starts from. An Agent-tool subagent is not a separate session. It shares your context window and ends with your turn.

You own that session's result. Check its pull request, and link it from your own pull request's "Eval" section.
