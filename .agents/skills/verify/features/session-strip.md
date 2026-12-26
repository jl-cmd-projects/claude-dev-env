# Session strip

Session strip renders a status, now line, moves row, goal flag, and expandable step panels above the Claude Code message box across desktop, terminal, VS Code, and mobile surfaces.

## Sub-features

- `session-strip-verify` runs the package verification skill at `packages/session-strip/.agents/skills/verify/SKILL.md`.
- `session-strip-desktop-app` proves visual output in the shipped Claude desktop app across three releases via `mod-in-desktop-app`.

## How to get to it (user POV)

- Install `session-strip@claude-dev-env` in Claude Code or open a session with `--plugin-dir packages/session-strip`.

## Driving it with verify-session-strip

Preconditions:

- Node.js 22 or newer and `claude` are on `PATH`.
- Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs doctor` and require `Doctor command: ready`.

- **Verify package behavior.** Run `node packages/session-strip/.agents/skills/verify/scripts/verify-session-strip.mjs run --feature status`. The command validates the manifest, checks behavior inventory, drives live E2E tests, and writes proof logs to the printed evidence folder.
- **Verify desktop app visuals.** On 64-bit Ubuntu 24.04+ or in the `Mods in the desktop app (ubuntu)` CI job, run `node packages/claude-dev-env/.agents/skills/mod-in-desktop-app/scripts/verify-desktop-app.mjs run --mod packages/session-strip --out /tmp/session-strip-desktop`. The evidence folder contains light, open-move, and dark-theme screenshots for each release.

## Gotchas

- Windows machines can run every local `session-strip` validation, plugin test, and live E2E suite; the shipped Linux desktop app capture runs on 64-bit Ubuntu or in CI.
- See [packages/session-strip/.agents/skills/verify/SKILL.md](../../../../packages/session-strip/.agents/skills/verify/SKILL.md) for the full feature map.
