# Observability

This family records file edits for later checks.

## Checks

- `observability/session_file_edit_tracker.py` records edited file paths in a per-session tracker for the stage gate.

## When it fires

- `observability/session_file_edit_tracker.py` runs on `PostToolUse`, matcher `Write|Edit|MultiEdit|apply_patch`, timeout `30` seconds in `hooks.json`.

## Proving it

Preconditions:

- Run each command from the repository root with Python and pytest available. The tests redirect tracker paths to disposable directories.

- **Edit tracker.** Input is a Write payload with a file path and session ID. Run `python -m pytest packages/claude-dev-env/hooks/observability/test_session_file_edit_tracker.py -q`. The adjacent test observes the resolved path in that session's tracker.

## Gotchas

- The edit tracker never blocks a tool call. Its per-session file is read later by the stage gate.
