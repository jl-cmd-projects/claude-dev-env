---
name: build-eval
description: Evaluate skill discovery, behavior, contribution or context budget.
disable-model-invocation: true
---

See [evaluation design](reference/build-evaluation.md), [context budget](reference/context-budget.md) or [Codex review suite](evals/review/README.md). Validate graders and smoke two cases first. Distinguish stored replay, fresh recipe runs and full workflow runs.

For Claude Code 2.1.269+, wrap the skill outside all skills directories to avoid accidental activation. Include `.claude-plugin/plugin.json`, `skills/<name>`, spawned agents and linked docs at their relative paths. Run `claude plugin eval init --bare <case-name>` then the [graders and commands](reference/graders-and-commands.md). Keep working and output directories outside the plugin root because writes there fail only in the plugin arm.

Compare both arms in `aggregate-result.json`. Inspect `permission_denials` and outcomes before crediting tool attempts. Slash invocation bypasses Skill. Plain-language discovery requires implicit invocation. Use `--allow-tools` for writes and shell access, WSL2 for shell grants on Windows. The isolated sandbox omits user config, hooks and feature flags. Use the linked headless recipe for gated features. Clean up retained sandboxes.
