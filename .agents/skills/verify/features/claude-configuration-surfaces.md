# Claude configuration surfaces

The installer installs rules, skills, agents, commands, and the `CLAUDE.md` hub.

## Sub-features

- Global and path-scoped rules.
- Skill and agent discovery.
- The `CLAUDE.md` instruction hub.

## How to get to it (user POV)

Start a fresh Claude session after installation. The session loads the installed configuration for the current path.

## Driving it with Node.js

Run `npm test` from `packages/claude-dev-env`. Use the tests under `tests/fresh-session/` for the changed configuration.

## Gotchas

Fresh-session tests use disposable profiles and simulated fake probes by default (`transport: 'fake-probe'`); they do not cover `commands/` or the `@../AGENTS.md` indirection in `CLAUDE.md`. Live CLI launch is opt-in with `FRESH_SESSION_REAL_CLI=1` or `--real-cli` and explicit `FRESH_SESSION_MAIN_CLI`/`CLAUDE_CLI_BINARY`, `FRESH_SESSION_PROFILE_A_CLI`, and `FRESH_SESSION_PROFILE_B_CLI` binary mappings.
