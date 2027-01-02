#!/usr/bin/env python3
"""Run several hook scripts on one payload in one interpreter.

``cde-hooks`` starts this host once for an event in place of one Python process
per script, so the modules the scripts share load once::

    stdin:  the event payload
    argv:   stop-on-deny|run-all|overlap-nested  session/a.py  session/b.py
    stdout: [{"exitCode": 0, "stdout": ""}, {"exitCode": 0, "stdout": "{...}"}]

An exit 2 ends the batch, and ``stop-on-deny`` also ends it at a deny or block.
``overlap-nested`` runs the nested checkout hooks beside the scripts after them.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from hooks_constants.hosted_hook_runner import resolved_hook_script_path, run_hook_capturing_output
from hooks_constants.hosted_hook_runner_constants import BLOCKING_EXIT_CODE, REFUSAL_PATTERN
from hooks_constants.subprocess_window import hidden_window_creation_flags


def main() -> None:
    """Run each named script in order and print one result per script that ran."""
    stop_mode, *all_relative_paths = sys.argv[1:]
    payload_text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    all_results = []
    nested_run = None
    for each_path in all_relative_paths:
        script_path = resolved_hook_script_path(each_path)
        if stop_mode == "overlap-nested" and each_path == "lifecycle/nested_project_hooks.py":
            nested_run = subprocess.Popen(
                [sys.executable, script_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=hidden_window_creation_flags(),
            )
            nested_run.stdin.write(payload_text)
            nested_run.stdin.close()
            nested_run.stdin = None
            nested_index = len(all_results)
            continue
        sys.path.insert(0, str(Path(script_path).parent))
        hook_run = run_hook_capturing_output(script_path, payload_text)
        exit_code = 1 if hook_run.did_crash else hook_run.exit_code
        all_results.append({"exitCode": exit_code, "stdout": hook_run.captured_stdout})
        is_refusal = stop_mode == "stop-on-deny" and re.search(REFUSAL_PATTERN, hook_run.captured_stdout)
        if is_refusal or exit_code == BLOCKING_EXIT_CODE:
            break
    if nested_run is not None:
        nested_stdout, _ = nested_run.communicate()
        nested_outcome = {"exitCode": nested_run.returncode, "stdout": nested_stdout}
        if nested_run.returncode == BLOCKING_EXIT_CODE:
            del all_results[nested_index:]
        all_results.insert(nested_index, nested_outcome)
    sys.stdout.write(json.dumps(all_results))


if __name__ == "__main__":
    main()
