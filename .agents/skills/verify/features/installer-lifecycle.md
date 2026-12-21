# Installer lifecycle

The installer shows help, installs the package into a home directory, writes the Claude and Codex hook files, and uninstalls every tracked file. A scratch home stands in for the live home in every verification run.

## Sub-features

- `install-help` prints usage and writes nothing.
- `install-full` writes skills, hooks, rules, `CLAUDE.md`, a manifest, and a `settings.json` hook roster.
- `install-codex-hooks` writes `~/.codex/hooks.json` across `PreToolUse` (`multi_agent_v1__spawn_agent` and `Bash|PowerShell|exec_command|shell_command` -> `secret_input_gate.py`), `UserPromptSubmit` (excluding `turn_review_gate.py`, keeping `session/skill_loaded_reminder.py`), `PostToolUse` (`owned_pr_review_loop.py`), `Stop` (`open_tasks_stop_gate.py`), `SubagentStop` (`--codex-child-stop`), and `SessionStart` (`compaction_recall_prompt.py --codex`).
- `install-named-only-skills` copies skills with `disable-model-invocation: true` directly into `~/.claude/skills/`, keeps them out of `~/.agents/skills/`, links Codex-eligible ones into `~/.codex/skills/`, and registers them in `~/.gemini/config/skills.json` on default-home installs.
- `install-retired-prune` removes retired hook registrations on reinstall.
- `install-playtest` installs, then starts installed hooks from the roster the install wrote.
- `install-uninstall` removes the manifest and every tracked file.

## How to get to it (user POV)

- Run `node packages/claude-dev-env/bin/install.mjs --help`.
- Run `node packages/claude-dev-env/bin/install.mjs`, then open a Claude Code or Codex session.
- Run `node packages/claude-dev-env/bin/install.mjs --uninstall`.

## Driving it with Node.js

Preconditions:

- `node` and `python3` are on `PATH`.
- Every run sets `HOME`, `USERPROFILE`, `CODEX_HOME`, and `GIT_CONFIG_GLOBAL` to a scratch home. The helpers below do this.

- **Help, install, uninstall.** Run `node .agents/skills/verify/scripts/verify-installer.mjs run` from the repository root. The transcript reports `22/22 checks passed`, `ALL CHECKS PASSED`, and `Sandbox removed`.
- **Playtest.** Run `node packages/claude-dev-env/scripts/ci/install-playtest.mjs --home <scratch> --evidence <scratch>-evidence`. Exit code `0` and four `[PASS] playtest` lines for `install`, `session_start_hook`, `blocking_hook`, and `retired_deepen_absent`.
- **Codex hooks file.** Open `<scratch>/.codex/hooks.json`. Verify its commands point into `<scratch>/.codex/hooks/` and cover `PreToolUse` (`multi_agent_v1__spawn_agent` and `secret_input_gate.py`), `UserPromptSubmit` (without `turn_review_gate.py`), `PostToolUse`, `Stop`, `SubagentStop`, and `SessionStart`.
- **Broken install.** Overwrite `<scratch>/.claude/hooks/session/working_style_prompt.py` with `print("")`, then run the playtest again with `--home <scratch> --skip-install`. Exit code `1` and the line `[FAIL] playtest session_start_hook The hook wrote no SessionStart envelope`.
- **Red direction.** Run `node --test packages/claude-dev-env/scripts/ci/install-playtest.test.mjs`. It passes when the driver exits `0` on a fresh install and `1` after it writes a script that prints an empty line over the installed `working_style_prompt.py`.
- **Proof.** Keep `tests/audit/data/hook-linter-conversion/evidence/installer-transcript.json`, `installer-doctor.json` beside it, and `<scratch>-evidence`. The `run` helper writes both evidence files; `doctor` writes nothing. Remove `<scratch>` after the run.

## Gotchas

- Use a helper. A direct installer run writes to the live home directory and global Git configuration.
- `scripts/ci/scratch-home-install.mjs` owns the scratch home. The playtest and `scripts/ci/installer-lifecycle.mjs` both import it.
- The `install-playtest` CI job runs on Ubuntu. The `windows-installer-lifecycle` job runs the lifecycle on Windows.
