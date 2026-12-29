---
name: verify
description: Verifies the claude-dev-env command-line installer in a disposable home. Drives the lean-compaction and lean-start session plugins. Points to the skill that runs the Claude desktop app for a mod. Maps checks for configuration projections, hooks, policy lint, and continuous integration.
---

# Verify claude-dev-env

Run the installer with disposable home and Git configuration roots. Never use the live install commands for verification.

This skill and its feature maps live in `.agents/skills/verify/`, which Codex reads. `.claude/skills` and `.cursor/skills` are directory pointers to `.agents/skills`, so Claude Code and Cursor read the same files. Add a new feature map here and link it from `features/README.md`. `tests/test_repository_skill_pointers.py` fails when a pointer turns into a directory or a map is missing from the index.

## Launch

Run this command from the repository root:

```powershell
node .agents/skills/verify/scripts/verify-installer.mjs run
```

The command succeeds when the transcript reports `22/22 checks passed` and `ALL CHECKS PASSED`. The driver removes its sandbox before the helper exits.

## Doctor

Run the read-only environment check first:

```powershell
node .agents/skills/verify/scripts/verify-installer.mjs doctor
```

Continue only when the command prints `Doctor command: ready`. The doctor prints its checks and writes no file.

## Drive

`verify-installer.mjs run` covers the installer lifecycle only. It calls `.agents/skills/verify/scripts/driver.mjs`.

For a change under `packages/lean-compaction` or `packages/lean-start`, run `verify-session-plugins.mjs run`. It drives headless Claude Code sessions with and without the plugins against a local stand-in for the API.

For a change under `packages/session-strip`, follow its package verification skill at [packages/session-strip/.agents/skills/verify/SKILL.md](../../../packages/session-strip/.agents/skills/verify/SKILL.md) and run [mod-in-desktop-app](../../../packages/claude-dev-env/.agents/skills/mod-in-desktop-app/SKILL.md) for visual claims.

For a change to what a mod draws above the message box, follow the [mod-in-desktop-app](../../../packages/claude-dev-env/.agents/skills/mod-in-desktop-app/SKILL.md) skill. It saves the window of the desktop app itself, and it is the one way to claim what a mod looks like there.

For a change to the babysit gate or its registration, run `verify-babysit-handover.mjs run`. It drives live Opus sessions on the signed-in plan, with and without the gate.

For a pull request side-by-side behavioral and visual diff against `origin/main`, run `python3 packages/claude-dev-env/scripts/change_witness.py --repo . --base origin/main --head HEAD --request "<title and body>"` per [Change witness](features/change-witness.md).

For other changes, use the matching file in [features](features/README.md). Exercise each changed feature before you verify.

## Policy linter

Run `cde lint` through Node.js:

```powershell
node packages/claude-dev-env/bin/cde.mjs lint --files <path>
node packages/claude-dev-env/bin/cde.mjs lint --staged
node packages/claude-dev-env/bin/cde.mjs lint --base origin/main
node packages/claude-dev-env/bin/cde.mjs lint --repository
Get-Content -Raw .\src\file.py | node packages/claude-dev-env/bin/cde.mjs lint --text-as .\src\file.py
```

Use `--format text`, `--format json`, or `--format editor`. Relative `--files` and `--text-as` paths resolve from the caller directory, including a caller directory below the repository root. Use `--python <command>` to pick the Python interpreter.

Exit 0 is clean. Exit 1 reports diagnostics. Exit 2 reports invalid input or a launcher start failure. Exit 3 reports an incomplete rule run.

Do not run `node packages/claude-dev-env/bin/install.mjs` without an isolated home. That command writes to the user configuration directories.

## Evidence

`verify-session-plugins.mjs run` and `verify-babysit-handover.mjs run` each write their evidence to a new temporary folder and print the path. `verify-installer.mjs run` refreshes both tracked files in `tests/audit/data/hook-linter-conversion/evidence/`, so `git status` shows them changed after a run.

- `installer-doctor.json` records tool availability when the run started.
- `installer-transcript.json` records the command, exit status, actions, and results.

The transcript must show each installer step and its result. Inspect installed settings, Codex hooks, Git configuration, and manifests when a change affects them.

## Cleanup

The installer driver removes only the temporary directory that it creates. It does not kill processes by name.

After each run, confirm that the transcript contains `Sandbox removed`. Keep the evidence files.

## Helpers

Run these helpers:

```powershell
node .agents/skills/verify/scripts/verify-installer.mjs doctor
node .agents/skills/verify/scripts/verify-installer.mjs run
node --test .agents/skills/verify/scripts/verify-installer.test.mjs
node .agents/skills/verify/scripts/verify-session-plugins.mjs doctor
node .agents/skills/verify/scripts/verify-session-plugins.mjs run
node .agents/skills/verify/scripts/verify-babysit-handover.mjs doctor
node .agents/skills/verify/scripts/verify-babysit-handover.mjs run
python -m pytest packages/claude-dev-env/scripts/tests/test_policy_lint_selection.py packages/claude-dev-env/scripts/tests/test_policy_lint_rules_engine.py packages/claude-dev-env/scripts/tests/test_policy_lint_rules_registry.py packages/claude-dev-env/scripts/tests/test_cde_lint.py -q
node --test packages/claude-dev-env/bin/cde.test.mjs
```
