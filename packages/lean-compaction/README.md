# lean-compaction

When Claude Code compacts a long session, it sends the full text of every skill the session ever loaded with each request that follows. This plugin sends each skill's name, its file, and the arguments it was given. The agent reads the file again when the work in progress still follows that skill.

A skill with no folder on disk, such as a bundled one, is first saved in the session's scratchpad. It keeps its full text when it cannot be saved.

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
