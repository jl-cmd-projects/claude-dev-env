# standing-rules

This plugin does two things in Claude Code sessions.

- It checks each message a project thread or coordinator sends its user, on the session's own sign-in. It refuses three kinds: an ask for a step the agent can take and undo itself, an offer to waive a check whose cause is known, and an apology or a promise in place of a fix. The agent gets one sentence that says what to do in place of the ask. An ask that needs the user goes through.
- It prints [principles.md](principles.md) at the start of a session that has no `~/.agents/AGENTS.md`, which is where the `claude-dev-env` install puts the full instructions.

The check names only the project message tools. Claude Code prints the prompt of a check that refuses, so a terminal chat never runs it.

## Install

The `claude-dev-env` installer adds it. A project coordinator does not run that installer, so add this marketplace and plugin to the claude.ai account for those:

```
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install standing-rules@claude-dev-env
```
