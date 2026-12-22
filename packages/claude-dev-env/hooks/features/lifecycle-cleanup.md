# Lifecycle cleanup

This family runs nested checkout hooks, refreshes a worktree base, and clears stale session files. Its cleanup paths let the agent start and end a session without leftover hook state.

## Checks

- `lifecycle/nested_project_hooks.py` runs hook registrations from checkouts nested one level below a session directory. When several nested hooks refuse a tool call, the one refusal it returns carries every refusing hook's reason.
- `lifecycle/enter_worktree_origin_prefetch.py` fetches the default branch before a fresh worktree is created.
- `lifecycle/session_end_cleanup.py` removes old context cache files, temporary files, and transcript backups at session end.
- `lifecycle/status_page_wake.mjs` wakes the agent before its open agent status run goes stale. `status_update.mjs` records each session's latest run in `~/.claude/state/agent-status-runs/<session>.json`. At a stop the hook sleeps until 75 percent of the run's `heartbeat_seconds` past its `updated_at`, at most 540 seconds, then exits 2 with the page's title, its stale time and the run path when no newer write landed and the run is not finished or invalid. Otherwise, or when a later stop armed its own sleeper for the session, it exits 0 with no output.
- `session/plugin_data_dir_cleanup.py` removes empty plugin data directories at session start.
- `session/session_env_cleanup.py` clears the current Windows session environment directory and stale siblings at session start.
- `session/session_edit_tracker_cleanup.py` clears this session's edit tracker on a fresh start or session end.

## When it fires

- `lifecycle/nested_project_hooks.py` runs on `PreToolUse` matcher `*` at `120` seconds, `UserPromptSubmit` matcher empty at `120` seconds, and `SessionStart` matcher empty at `1800` seconds in `hooks.json`. The child hooks of one event share a budget 10 seconds under that event's timeout.
- `lifecycle/enter_worktree_origin_prefetch.py` runs on `PreToolUse`, matcher `EnterWorktree`, timeout `25` seconds in `hooks.json`.
- `lifecycle/session_end_cleanup.py` runs on `SessionEnd`, matcher empty, timeout `3` seconds in `hooks.json`.
- `lifecycle/status_page_wake.mjs` runs on `Stop`, timeout `600` seconds with `asyncRewake`, `rewakeMessage` and `rewakeSummary` in `hooks.json`, so the turn ends at once and the sleep runs in the background. The installer writes it into no Codex or Cursor hook.
- `session/plugin_data_dir_cleanup.py` and `session/session_env_cleanup.py` run on `SessionStart`, matcher empty, timeout `10` seconds each in `hooks.json`.
- `session/session_edit_tracker_cleanup.py` runs on `SessionStart`, matcher empty, timeout `10` seconds and `SessionEnd`, matcher empty, timeout `3` seconds in `hooks.json`.

## Proving it

Preconditions:

- Run each command from the repository root with Python and pytest available. The tests and direct cache probe use disposable directories.

- **Nested checkout hooks.** Input is a session started above a child checkout with its own hooks. Run `python -m pytest packages/claude-dev-env/hooks/lifecycle/test_nested_project_hooks.py packages/claude-dev-env/hooks/lifecycle/test_nested_project_hooks_discovery.py -q`. The adjacent test observes the child hook running in its checkout. The discovery test observes which checkouts and command hooks `lifecycle/nested_project_hooks_discovery.py` selects.
- **Worktree move.** Input is an `EnterWorktree` call with a path, in a cloud session. The same test file observes a deny that names `cd` for a path outside `.claude/worktrees/`, and no decision for one inside it or for a local session.
- **Worktree fetch.** Input is an `EnterWorktree` call without a path. Run `python -m pytest packages/claude-dev-env/hooks/lifecycle/test_enter_worktree_origin_prefetch.py -q`. The adjacent test observes a fetch attempt and a zero exit even when a remote is absent.
- **Session-end cache.** Input is an aged `claude-ctx-` cache file in a disposable directory. Run `python -c 'import os, runpy, tempfile; from pathlib import Path; directory=tempfile.TemporaryDirectory(); root=Path(directory.name); entry=root/"claude-ctx-old.json"; entry.write_text("{}"); os.utime(entry,(0,0)); module=runpy.run_path("packages/claude-dev-env/hooks/lifecycle/session_end_cleanup.py"); module["purge_old_entries"](str(root),7); assert not entry.exists(); directory.cleanup(); print("stale cache entry removed")'`. The command prints `stale cache entry removed`. This script has no adjacent behavior test.
- **Plugin data cleanup.** Input is an empty plugin data directory. Run `python -m pytest packages/claude-dev-env/hooks/session/test_plugin_data_dir_cleanup.py -q`. The adjacent test observes its removal and preserves directories with files.
- **Session environment cleanup.** Input is a current Windows session environment directory or an aged sibling. Run `python -m pytest packages/claude-dev-env/hooks/session/test_session_env_cleanup.py -q`. The adjacent test observes removal while recent siblings remain.
- **Edit tracker cleanup.** Input is a fresh SessionStart or SessionEnd payload. Run `python -m pytest packages/claude-dev-env/hooks/session/test_session_edit_tracker_cleanup.py -q`. The adjacent test observes removal for that session and preservation on resume.
- **Status page wake.** Input is a status run recorded for a session, last written with no newer write before its due time. Run `cd packages/claude-dev-env && node --test hooks/lifecycle/status_page_wake.test.mjs`. The test observes exit 2 with the stale time on stderr for that run, and exit 0 with no output after a newer write, a finished run, or no recorded run.

## Gotchas

- The nested checkout runner forwards child denials and asks, a denial ahead of an ask. It drops child allow decisions so a child cannot widen permission.
- Worktree prefetch applies to fresh creation and exits zero after a failed fetch.
- Session-end cleanup has no adjacent behavior test. Its direct probe calls `purge_old_entries` with an isolated directory.
- The session edit tracker survives a compact or resume. Cleanup targets the current session only.
