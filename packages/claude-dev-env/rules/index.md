# Rules
Each line names a rule and its trigger. On a match, open the guide and follow it in full.

- **Plain language** ([guide](../docs/rule-guides/asd-ste100-language.md)). Writing chat, narration, or repository prose.
- **No contrast framing** ([guide](../docs/rule-guides/no-contrast-framing.md)). Any sentence a person reads.
- **Research mode** ([guide](../docs/rule-guides/research-mode.md)). Any claim, recommendation, or advice.
- **Verify before asking** ([guide](../docs/rule-guides/verify-before-asking.md)). Before a clarifying question.
- **Verified work** ([guide](../docs/rule-guides/verified-work.md)). Any task.
- **Direct to main** ([guide](../docs/rule-guides/direct-to-main.md)). Planning, committing, or opening a pull request for work in more than one piece.
- **Verify runtime state** ([guide](../docs/rule-guides/verify-runtime-state.md)). Before you say a component works, is healthy, or is not the cause.
- **Explore thoroughly** ([guide](../docs/rule-guides/explore-thoroughly.md)). Before you log, plan, delegate, or build an ask.
- **Features start with an eval** ([guide](../docs/rule-guides/features-start-with-an-eval.md)). Feature changing an agent file.
- **Request scope** ([guide](../docs/rule-guides/request-scope.md)). Asked if part of a block is still needed, or to change one.
- **Fix the root problem** ([guide](../docs/rule-guides/fix-the-root-problem.md)). Fixing a broken part, a fix that waits on a sign-in or password, or a request to route around one.
- **No outs** ([guide](../docs/rule-guides/no-outs.md)). Rules, PR bodies, failure reports.
- **Shell invocation** ([guide](../docs/rule-guides/shell-invocation.md)). Any Bash command or permission rule.
- **Destructive commands** ([guide](../docs/rule-guides/destructive-commands.md)). Removing files.
- **Filesystem search** ([guide](../docs/rule-guides/filesystem-search.md)). Finding files by name, path, size, or date.
- **Clean up temporary files** ([guide](../docs/rule-guides/cleanup-temp-files.md)). Creating scratch files or debug dumps.
- **Pull request lifecycle**. Before a commit, push, PR action, or merge. Load the `pr-lifecycle` skill; a hook denies those until it does. A subagent with no Skill tool reads the whole `~/.agents/skills/pr-lifecycle/SKILL.md` with the Read tool.
- **Session title** ([guide](../docs/rule-guides/session-title.md)). A tool named `*__set_session_title` exists.
- **Durable facts only** ([guide](../docs/rule-guides/memory-stores-durable-facts.md)). Writing auto-memory or a `MEMORY.md` entry.
