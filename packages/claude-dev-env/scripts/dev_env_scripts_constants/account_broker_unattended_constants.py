"""Names the account broker uses for the unattended launch profile."""

from __future__ import annotations

UNATTENDED_ADAPTER_DIRECTORY_NAME: str = "unattended-adapter"
UNATTENDED_ADAPTER_MODULE_NAME: str = "unattended_adapter"
UNATTENDED_ADAPTER_MODULE_FILE_NAME: str = "unattended_adapter.py"
SCRIPTS_PARENT_ANCHOR_DEPTH: int = 1
PROFILE_DIRECTORY_NAME: str = "unattended-profiles"
PROFILE_FILE_SUFFIX: str = ".json"
EMPTY_MCP_CONFIG_FILE_NAME: str = "empty-mcp-config.json"
PROFILE_NAME_DIGEST_LENGTH: int = 12
PROFILE_JSON_INDENT: int = 2
ALL_ADAPTER_FAILURE_TYPES: tuple[type[Exception], ...] = (
    ArithmeticError,
    AssertionError,
    AttributeError,
    ImportError,
    LookupError,
    NameError,
    OSError,
    RuntimeError,
    SyntaxError,
    TypeError,
    ValueError,
)
