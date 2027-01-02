"""Constants for the per-session state files hooks keep.

The session-id sanitize pattern and its fallback name, the SessionStart source
key, the atomic-write shape, and the lock filename suffix and acquire timing.
"""

from __future__ import annotations

import re

STATE_FILE_DEFAULT_SESSION_ID: str = "default"
SESSION_ID_UNSAFE_CHARACTERS_PATTERN: re.Pattern[str] = re.compile(r"[^A-Za-z0-9_-]")

SESSION_START_SOURCE_PAYLOAD_KEY: str = "source"

STATE_FILE_ATOMIC_WRITE_SUFFIX: str = ".tmp"
STATE_FILE_JSON_INDENT_SPACES: int = 2

SESSION_EDIT_LOCK_FILE_SUFFIX: str = ".lock"
LOCK_ACQUIRE_TIMEOUT_SECONDS: float = 5.0
LOCK_ACQUIRE_RETRY_SECONDS: float = 0.01
