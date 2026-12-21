# Scoped installation

The installer can select groups, profiles, or one explicit destination.

## Sub-features

- `--only` group selection.
- Named profiles.
- An explicit `--target` directory.

## How to get to it (user POV)

Use `--only core`, `--profile <name>`, `--profiles <names>`, or `--target <path>` with the installer.

## Driving it with Node.js

Run `node --test packages/claude-dev-env/bin/install.profiles.test.mjs packages/claude-dev-env/bin/install.profile-root.test.mjs packages/claude-dev-env/bin/install.profile-settings.test.mjs` for profile/target selection and isolation, or `packages/claude-dev-env/bin/install.test.mjs` for group/Stop-gate coverage.

## Gotchas

Every destination must remain inside a disposable test root. `--target` and `--profile`/`--profiles` are mutually exclusive, precedence is `--target > CLAUDE_CONFIG_DIR > ~/.claude`, `--only` takes a space-separated value (not `--only=`), and non-default targets isolate `<root-name>.agents` and `CODEX_HOME`.
