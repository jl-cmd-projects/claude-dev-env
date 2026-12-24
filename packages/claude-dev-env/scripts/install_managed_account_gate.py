#!/usr/bin/env python3
"""Put the chosen account gate in the PC's managed settings, so every local run loads it.

User settings do not reach a run that skips them, such as an Agent SDK run or one with
``--setting-sources project``. Managed settings do. Run this once as administrator::

    python install_managed_account_gate.py            -> gate file written
    python install_managed_account_gate.py --remove   -> gate file removed
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

GATE_TIMEOUT_SECONDS = 60
GATE_PATH = Path.home() / ".claude" / "hooks" / "blocking" / "chosen_account_gate.py"
MANAGED_FILE = (
    Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    / "ClaudeCode"
    / "managed-settings.d"
    / "50-chosen-account-gate.json"
)


def managed_settings(python_path: Path, gate_path: Path) -> dict[str, object]:
    """Return the settings that run the gate before every prompt."""
    command = f'"{python_path.as_posix()}" "{gate_path.as_posix()}"'
    gate_hook = {"type": "command", "command": command, "timeout": GATE_TIMEOUT_SECONDS}
    return {"hooks": {"UserPromptSubmit": [{"hooks": [gate_hook]}]}}


def main() -> int:
    if "--remove" in sys.argv[1:]:
        MANAGED_FILE.unlink(missing_ok=True)
        print(f"removed: {MANAGED_FILE}")
        return 0
    if not GATE_PATH.is_file():
        print(f"Install claude-dev-env first: {GATE_PATH} is missing.", file=sys.stderr)
        return 1
    MANAGED_FILE.parent.mkdir(parents=True, exist_ok=True)
    settings_text = json.dumps(managed_settings(Path(sys.executable), GATE_PATH), indent=2)
    MANAGED_FILE.write_text(settings_text + "\n", encoding="utf-8")
    print(f"written: {MANAGED_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
