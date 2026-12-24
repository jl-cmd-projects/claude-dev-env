"""Paths and limits for the installer of the PC-wide account gate."""

from __future__ import annotations

import os
from pathlib import Path

GATE_TIMEOUT_SECONDS = 60
ALL_ISOLATED_FLAGS = ("-I", "-X", "utf8")
HOOKS_SOURCE = Path(__file__).resolve().parents[2] / "hooks"
PROGRAM_FOLDER = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "ClaudeCode"
SETTINGS_PART = "managed-settings.d/50-chosen-account-gate.json"
GATE_PART = "blocking/chosen_account_gate.py"
ALL_COPIED_PARTS = (
    GATE_PART,
    "hooks_constants/__init__.py",
    "hooks_constants/chosen_account_gate_constants.py",
    "hooks_constants/cloud_session.py",
    "hooks_constants/cloud_session_constants.py",
    "hooks_constants/hook_block_logger.py",
    "hooks_constants/windows_process_chain.py",
    "hooks_constants/windows_process_chain_constants.py",
)
SETTINGS_INDENT = 2
