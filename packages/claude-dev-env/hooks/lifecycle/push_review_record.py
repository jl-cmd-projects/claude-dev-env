#!/usr/bin/env python3
"""SubagentStop hook that records a reviewer's verdict or a lean pass for the push gates."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_git_hooks_directory = str(Path(__file__).resolve().parents[1] / "git-hooks")
if _git_hooks_directory not in sys.path:
    sys.path.insert(0, _git_hooks_directory)

from cleanup_push_gate import default_record_directory
from lean_pass import record_pass
from push_review_gate import record_review_report


def main() -> None:
    """Read the SubagentStop payload and record the verdict or lean pass it closes with."""
    payload = json.loads(sys.stdin.buffer.read())
    report = payload.get("last_assistant_message")
    record_review_report(report)
    record_pass(report, default_record_directory())


if __name__ == "__main__":
    main()
