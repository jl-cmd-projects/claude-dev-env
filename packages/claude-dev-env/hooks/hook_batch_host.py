#!/usr/bin/env python3
"""Run several hook scripts on one payload in one interpreter.

``cde-hooks`` starts this host once for an event in place of one Python process
per script, so the modules the scripts share load once::

    stdin:  the event payload
    argv:   stop-on-deny|run-all  session/a.py  session/b.py
    stdout: [{"exit": 0, "stdout": ""}, {"exit": 0, "stdout": "{...}"}]

An exit 2 ends the batch, and ``stop-on-deny`` also ends it at a deny or block.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from hooks_constants.hosted_hook_runner import (
    HostedHookRun,
    resolved_hook_script_path,
    run_hook_capturing_output,
)
from hooks_constants.hosted_hook_runner_constants import BLOCKING_EXIT_CODE


def _is_refusal(hook_run: HostedHookRun) -> bool:
    try:
        hook_output = json.loads(hook_run.captured_stdout)
    except ValueError:
        return False
    if not isinstance(hook_output, dict):
        return False
    specific_output = hook_output.get("hookSpecificOutput")
    permission = specific_output.get("permissionDecision") if isinstance(specific_output, dict) else None
    return permission in ("deny", "block") or hook_output.get("decision") == "block"


def main() -> None:
    """Run each named script in order and print one result per script that ran."""
    stop_mode, *all_relative_paths = sys.argv[1:]
    payload_text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    all_results = []
    for each_path in all_relative_paths:
        script_path = resolved_hook_script_path(each_path)
        sys.path.insert(0, str(Path(script_path).parent))
        hook_run = run_hook_capturing_output(script_path, payload_text)
        exit_code = 1 if hook_run.did_crash else hook_run.exit_code
        all_results.append({"exit": exit_code, "stdout": hook_run.captured_stdout})
        if exit_code == BLOCKING_EXIT_CODE or (stop_mode == "stop-on-deny" and _is_refusal(hook_run)):
            break
    sys.stdout.write(json.dumps(all_results))


if __name__ == "__main__":
    main()
