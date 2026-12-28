# Rules

- **No contrast framing** ([guide](../docs/rule-guides/no-contrast-framing.md)). Any person-facing sentence.
- **Research mode** ([guide](../docs/rule-guides/research-mode.md)). Claims, recommendations, or advice.
- **Verify runtime state** ([guide](../docs/rule-guides/verify-runtime-state.md)). Before saying a component works, is healthy, or is ruled out.
- **Features start with an eval** ([guide](../docs/rule-guides/features-start-with-an-eval.md)). Features changing an agent file.
- **Fix the root problem** ([guide](../docs/rule-guides/fix-the-root-problem.md)). Broken parts, sign-in/password waits, or routing around one.
- **Fault reports** ([guide](../docs/rule-guides/fault-reports.md)). The user names something wrong.
- **No outs** ([guide](../docs/rule-guides/no-outs.md)). Rules, PR bodies, failure reports.
- **Shell invocation** ([guide](../docs/rule-guides/shell-invocation.md)). Bash commands or permission rules.
- **Destructive commands** ([guide](../docs/rule-guides/destructive-commands.md)). Removing files.
- **Filesystem search** ([guide](../docs/rule-guides/filesystem-search.md)). Finding files by name, path, size, or date.
- **Clean up temporary files** ([guide](../docs/rule-guides/cleanup-temp-files.md)). Scratch files or debug dumps.
- **Pull request lifecycle**. Never edit release bot titles or bodies. Publish images the way the repository's guide says, or upload small pictures with `gh_artifact_upload.py` when it names none. Every other file goes to Google Drive, never to a GitHub release. See the `pr-lifecycle` skill.
- **Durable facts only** ([guide](../docs/rule-guides/memory-stores-durable-facts.md)). Writing auto-memory or `MEMORY.md`.
