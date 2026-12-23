# lean-start

Every request in Claude Code carries the same fixed text: tool definitions, the skill list and the project rules. This plugin makes that text smaller.

- Rarely used tools (the desktop app's browser tools, `Workflow`, `ScheduleWakeup`, `ReadNotifications`, `SearchPlugins`, `SuggestPluginInstall` and `SuggestSkills`) wait behind `ToolSearch`. The agent loads one when it needs it.
- The first line of a skill description is cut to its opening words when it is over 100 characters. One with a limit word, such as "never", "only", "requires" or "instead", stays whole. A limit in other words can be cut from the list, and loading the skill does not bring it back.
- `## In Plain Words` sections leave the rules, because they say again what the rule above them says. A section with a link or a code block stays.

## Install

```
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install lean-start@claude-dev-env
```

A new session picks it up. An open session keeps its tool list until `/clear`.

## Test

```
claude plugin validate packages/lean-start
claude plugin test packages/lean-start
```
