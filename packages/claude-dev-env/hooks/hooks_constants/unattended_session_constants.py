"""Names the hooks use to find the shared unattended adapter."""

from __future__ import annotations

SHARED_DIRECTORY_NAME: str = "_shared"
UNATTENDED_ADAPTER_DIRECTORY_NAME: str = "unattended-adapter"
SCRIPTS_DIRECTORY_NAME: str = "scripts"
UNATTENDED_ADAPTER_MODULE_NAME: str = "unattended_adapter"
UNATTENDED_ADAPTER_MODULE_FILE_NAME: str = "unattended_adapter.py"
CLAUDE_CONFIG_DIR_ENVIRONMENT_VARIABLE: str = "CLAUDE_CONFIG_DIR"
DEFAULT_MANAGED_ROOT_NAME: str = ".claude"
AGENTS_DIRECTORY_SUFFIX: str = ".agents"
HOOKS_DIRECTORY_NAME: str = "hooks"
INSTALL_ROOT_ANCHOR_DEPTH: int = 2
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
