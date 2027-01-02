# Grok worker briefs

Fill [the worker brief](../../../../docs/agent-spawn-protocol.md#the-brief), installed at `~/.claude/docs/agent-spawn-protocol.md`, for each worker. It carries the task and the report shape.
Write it to one part file, add the lines below for the worker's `tool_profile` as a second part, and list both absolute paths in `prompt_parts`, brief first.

The launcher puts the profile's own ban ahead of the parts and appends `## Working principles` from `~/.claude/_shared/prompt-principles/principles.md`, so `readonly` may not write, edit, or run shell commands, and `build` may never commit, push, or call `gh`. When drafting a standalone brief without the launcher, include `## Working principles` verbatim from `~/.claude/_shared/prompt-principles/principles.md`.

## Lines for a `readonly` worker

Set `is_repo_only: true` when the question needs only the repository. The launcher then turns web search off.

```text
Read the named paths, then their direct callers and callees as needed.
Cite every claim with file:line. Label anything you could not prove `unverified`.
Stay inside the listed paths. Name anything outside them under Open.
Done means the question is answered with that evidence, or the exact gap that blocks an answer is named.
```

## Lines for a `build` worker

```text
Read the files you may change before you edit them.
Prove each Done when line: by the end-to-end proof when it shows the line, otherwise by a test. For new behavior, run that proof red first.
Under Proof, give the failing command and output from before the change for each test you added or changed, then the passing one.
Fix root causes, keep cold bugfixes simple, run the named test commands, and leave the tree ready to stage.
Never change Git config. A file outside May change goes under Open, unedited.

Do not add code comments. Preserve existing comments. Docstrings remain allowed.
When a change touches code that an existing comment describes or is attached to, remove that comment in the same change and carry its meaning through clear names and structure. Leave comments tied to untouched code unchanged. Keep comment cleanup inside the requested task.
Production and tests follow one rule. Changed directive, TODO, FIXME, HACK, XXX, and type-ignore comments are removed.
```
