# Rules
On a trigger match, read the linked guide and follow it in full.

- **Plain language** ([guide](../docs/rule-guides/asd-ste100-language.md)). Chat, narration, or repo prose.
- **No contrast framing** ([guide](../docs/rule-guides/no-contrast-framing.md)). Any person-facing sentence.
- **Research mode** ([guide](../docs/rule-guides/research-mode.md)). Claims, recommendations, or advice.
- **Verify before asking** ([guide](../docs/rule-guides/verify-before-asking.md)). Before clarifying questions.
- **Verified work** ([guide](../docs/rule-guides/verified-work.md)). Any task.
- **Verify runtime state** ([guide](../docs/rule-guides/verify-runtime-state.md)). Before saying a component works, is healthy, or is ruled out.
- **Explore thoroughly** ([guide](../docs/rule-guides/explore-thoroughly.md)). Before logging, planning, delegating, or building an ask.
- **Features start with an eval** ([guide](../docs/rule-guides/features-start-with-an-eval.md)). Features changing an agent file.
- **Request scope** ([guide](../docs/rule-guides/request-scope.md)). Asked if part of a block is needed or to change one.
- **Fix the root problem** ([guide](../docs/rule-guides/fix-the-root-problem.md)). Broken parts, sign-in/password waits, or routing around one.
- **No outs** ([guide](../docs/rule-guides/no-outs.md)). Rules, PR bodies, failure reports.
- **Shell invocation** ([guide](../docs/rule-guides/shell-invocation.md)). Bash commands or permission rules.
- **Destructive commands** ([guide](../docs/rule-guides/destructive-commands.md)). Removing files.
- **Filesystem search** ([guide](../docs/rule-guides/filesystem-search.md)). Finding files by name, path, size, or date.
- **Clean up temporary files** ([guide](../docs/rule-guides/cleanup-temp-files.md)). Scratch files or debug dumps.
- **Pull request lifecycle**. Before commits, pushes, PR actions, or merges, load the `pr-lifecycle` skill (a hook denies those until it does; subagents without Skill read the whole `~/.agents/skills/pr-lifecycle/SKILL.md` with the Read tool).
- **Session title** ([guide](../docs/rule-guides/session-title.md)). When `*__set_session_title` exists.
- **Durable facts only** ([guide](../docs/rule-guides/memory-stores-durable-facts.md)). Writing auto-memory or `MEMORY.md`.
