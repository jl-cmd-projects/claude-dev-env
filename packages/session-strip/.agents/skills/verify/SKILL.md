---
name: verify
description: Verifies the session-strip Claude Code plugin (AbovePrompt strip across desktop, terminal, VS Code, and mobile surfaces). Runs plugin validation, hook tests, live E2E suites, and routes visual desktop-app proof to mod-in-desktop-app. Use before committing session-strip changes or proving any strip behavior.
---

# Verify session-strip

This skill drives `packages/session-strip` in isolated disposable sandboxes and captures proof transcripts into a named evidence folder that survives cleanup. Visual desktop-app proof runs through [mod-in-desktop-app](../../../../claude-dev-env/.agents/skills/mod-in-desktop-app/SKILL.md).

## Launch

`session-strip` is a Claude Code plugin loaded per session with no long-lived server. Launch validates the plugin manifest and starts each drive in its own isolated `session-strip-e2e-*` sandbox:

```powershell
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature status
```

Ready state: `claude plugin validate packages/session-strip` exits `0`, and each live E2E test runs with isolated `HOME`, `USERPROFILE`, `CLAUDE_CONFIG_DIR`, and `CLAUDE_CODE_TMPDIR`. Concurrent runs share no state.

## Doctor

Run the read-only environment check first:

```powershell
node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor
```

Continue only when it prints `Doctor command: ready`. See [Doctor checks](reference/doctor.md) for every field checked.

## Drive

Run a mapped feature locally with `verify-session-strip.mjs run --feature <status|moves|press|secrets|plugin|all>` (add `--out <folder>` to pick the evidence path). Read the [feature map](features/README.md) before driving a feature.

For visual claims in the Claude desktop app (goal flag, moves row, colored bars and marks, pressed move with action dots, and dark theme), run `mod-in-desktop-app` on 64-bit Ubuntu 24.04+ or check the `Mods in the desktop app (ubuntu)` CI artifact:

```bash
node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs run --mod packages/session-strip --out /tmp/session-strip-desktop
```

## Evidence

`verify-session-strip.mjs run` writes `doctor.json`, `summary.json`, and `<step>.log` into the printed evidence folder. See [Evidence and proof standards](reference/evidence.md) for required artifacts and desktop-app screenshot rules.

## Cleanup

Every live E2E test stops only its own sandbox processes via `e2e/sweeper.mjs` and deletes its sandbox directory. `verify-session-strip.mjs` removes its scratch directory on exit and keeps the evidence folder intact. Never kill processes by name.

## Helpers

See [Helper commands](reference/helpers.md) for all runnable invocations of `verify-session-strip.mjs` and `verify-desktop-app.mjs`.

To keep this verification map aligned as `session-strip` evolves, run `/maintain-verification-skill`.
