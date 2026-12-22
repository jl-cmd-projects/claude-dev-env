# lean-compaction

When Claude Code compacts a long session, it sends the full text of every skill the session ever loaded with each request that follows. This plugin saves that text in the session's scratchpad and sends each skill's name and file. The agent reads the file again when the work in progress still follows that skill.

A skill that cannot be saved keeps its full text. The list stays with the conversation, so it survives a resume. A subagent's own compaction is left as it is.

## Install

```
claude plugin marketplace add jl-cmd-projects/claude-dev-env
claude plugin install lean-compaction@claude-dev-env
```

A session that is already open picks it up after `/reload-plugins`.

## Test

```
claude plugin validate packages/lean-compaction
claude plugin test packages/lean-compaction
```
