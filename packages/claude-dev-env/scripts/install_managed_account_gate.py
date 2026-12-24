#!/usr/bin/env python3
"""Put the chosen account gate in the PC's managed settings, so every local run loads it.

User settings do not reach a run that skips them, such as an Agent SDK run or one with
``--setting-sources project``. Managed settings do. The gate is copied beside them, where
only an administrator can change it. Run this once as administrator, and again after the
gate changes::

    python install_managed_account_gate.py            -> gate copied, settings written
    python install_managed_account_gate.py --remove   -> settings removed

``--remove`` keeps the copied gate: a session that still holds the old settings would have
every prompt blocked by a missing script.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from dev_env_scripts_constants.managed_account_gate_constants import (
    ALL_COPIED_PARTS,
    ALL_ISOLATED_FLAGS,
    GATE_PART,
    GATE_TIMEOUT_SECONDS,
    HOOKS_SOURCE,
    PROGRAM_FOLDER,
    SETTINGS_INDENT,
    SETTINGS_PART,
)


def psutil_file() -> str:
    """Return where this Python finds psutil without the user's own packages, or an empty string."""
    command = [sys.executable, *ALL_ISOLATED_FLAGS, "-c", "import psutil; print(psutil.__file__)"]
    done = subprocess.run(command, capture_output=True, encoding="utf-8", check=False)
    return done.stdout.strip()


def python_refusal() -> str | None:
    """Say why this Python must not run a PC-wide gate.

    Returns:
        The reason in one line, or None when this Python may run it.
    """
    if sys.prefix != sys.base_prefix:
        return f"{sys.prefix} is a virtual environment. Use the Python installed for all users."
    psutil_path = psutil_file()
    for each_path in filter(None, (sys.executable, sys.base_prefix, psutil_path)):
        if Path(each_path).resolve().is_relative_to(Path.home().resolve().parent):
            return f"{each_path} is in a folder a user can change. Use the Python installed for all users."
    if not psutil_path:
        return (
            "the gate needs psutil in this Python. In this administrator "
            f'window run: & "{sys.executable}" -s -m pip install psutil'
        )
    return None


def managed_settings(python_path: Path, gate_path: Path) -> dict[str, object]:
    """Build the settings that run the gate before every prompt.

    Args:
        python_path: The Python that runs the gate.
        gate_path: The protected copy of the gate.

    Returns:
        The managed settings, with the gate as a prompt hook.
    """
    gate_hook = {
        "type": "command",
        "command": str(python_path),
        "args": [*ALL_ISOLATED_FLAGS, str(gate_path)],
        "timeout": GATE_TIMEOUT_SECONDS,
    }
    return {"hooks": {"UserPromptSubmit": [{"hooks": [gate_hook]}]}}


def main() -> int:
    """Install the gate, or remove its settings with ``--remove``.

    Returns:
        Zero on success, or one when nothing was installed.
    """
    settings_file = PROGRAM_FOLDER / SETTINGS_PART
    hooks_folder = PROGRAM_FOLDER / "hooks"
    if "--remove" in sys.argv[1:]:
        settings_file.unlink(missing_ok=True)
        print(f"removed: {settings_file}")
        return 0
    refusal = python_refusal()
    if refusal is not None:
        print(f"Not installed: {refusal}", file=sys.stderr)
        return 1
    settings = managed_settings(Path(sys.executable), hooks_folder / GATE_PART)
    try:
        for each_part in ALL_COPIED_PARTS:
            (hooks_folder / each_part).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HOOKS_SOURCE / each_part, hooks_folder / each_part)
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        settings_file.write_text(json.dumps(settings, indent=SETTINGS_INDENT) + "\n", encoding="utf-8")
    except OSError as error:
        print(f"Not installed: {error}", file=sys.stderr)
        return 1
    print(f"written: {settings_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
