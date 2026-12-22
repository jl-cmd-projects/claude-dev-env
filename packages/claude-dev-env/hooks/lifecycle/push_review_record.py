#!/usr/bin/env python3
"""SubagentStop hook that records a reviewer subagent's verdict for the push gate."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_git_hooks_directory = str(Path(__file__).resolve().parents[1] / "git-hooks")
if _git_hooks_directory not in sys.path:
    sys.path.insert(0, _git_hooks_directory)

from push_review_gate import record_review_report


def main() -> None:
    """Read the SubagentStop payload and record any review verdict it closes with."""
    payload = json.loads(sys.stdin.buffer.read())
    record_review_report(payload.get("last_assistant_message"))


if __name__ == "__main__":
    main()
