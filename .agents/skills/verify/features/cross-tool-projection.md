# Cross-tool projection

The package projects shared rules, hooks, guidance, and skill visibility across Claude, shared `~/.agents`, Codex, Cursor, and Antigravity.

## Sub-features

- Claude settings, instruction hub, hooks, and `~/.claude/skills` (symlinks for model-invocable skills, directories for `disable-model-invocation: true` skills).
- Direct Codex projection (`~/.codex/rules/claude-dev-env.rules`, `~/.codex/AGENTS.md`, trimmed Sol setting, `~/.codex/hooks.json`, and named-only skill links in `~/.codex/skills/`) plus the separate opt-in `codex-compat` materializer.
- Cursor native hooks in `~/.cursor/hooks.json` (`sessionStart` guidance and `stop` open-tasks gate). Older generated `~/.cursor/rules`, `.sync-manifest.json`, and `~/.cursor/skills` are pruned on install.
- Antigravity shared rules in `~/.gemini/AGENTS.md`, hooks in `~/.gemini/config/hooks.json`, and named-only skill registration in `~/.gemini/config/skills.json` (zero symlinks or junctions needed; managed through `packages/claude-dev-env/bin/skill-invocation-policy.mjs`).

## How to get to it (user POV)

Run the installer for Claude, Codex, Cursor, and Antigravity projections. Run the optional `codex-compat` command only when converting Claude agents into Codex TOML or adding its `code_rules_enforcer.py` hook.

## Driving it with Node.js

Run `node .agents/skills/verify/scripts/verify-installer.mjs run` for the installer projection (including `~/.claude/skills` and `~/.gemini/config/skills.json`), `node --test packages/claude-dev-env/bin/install.agent-guidance.e2e.test.mjs packages/claude-dev-env/bin/skill-invocation-policy.test.mjs packages/claude-dev-env/bin/install.codex-rules.test.mjs packages/claude-dev-env/bin/install.cursor-rules.test.mjs packages/claude-dev-env/bin/antigravity-hooks.test.mjs packages/claude-dev-env/bin/codex-compat.test.mjs`, and `python -m pytest packages/claude-dev-env/scripts/tests/test_codex_compat_materializer.py -q`.

## Gotchas

The installer and the `codex-compat` materializer have different owners. `repository_policy.py` enforces cross-harness skill parity and single-owner writes to `.gemini/config/skills.json`.
