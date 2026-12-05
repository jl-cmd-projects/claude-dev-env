"""Config filenames and table names used when a validator resolves its config.

A ``pyproject.toml`` nests each tool's settings under ``[tool.<name>]``, while
dedicated files (``mypy.ini``, ``.mypy.ini``, ``.ruff.toml``, ``ruff.toml``)
configure their tool directly. These names live here so the discovery module
carries no inline filename or table literals.
"""

__all__ = [
    "ALL_MYPY_CONFIG_FILENAMES",
    "ALL_MYPY_INI_FILENAMES",
    "ALL_RUFF_CONFIG_FILENAMES",
    "ALL_RUFF_TOML_FILENAMES",
    "CONFIG_FILE_ENCODING",
    "DOT_MYPY_INI_FILENAME",
    "DOT_RUFF_TOML_FILENAME",
    "MYPY_INI_FILENAME",
    "MYPY_INI_MODULE_SECTION_PREFIX",
    "MYPY_INI_SECTION_NAME",
    "MYPY_TOOL_TABLE_NAME",
    "RUFF_TOML_FILENAME",
    "RUFF_TOOL_TABLE_NAME",
    "TOOL_TABLE_KEY",
]

TOOL_TABLE_KEY: str = "tool"
MYPY_TOOL_TABLE_NAME: str = "mypy"
RUFF_TOOL_TABLE_NAME: str = "ruff"
MYPY_INI_FILENAME: str = "mypy.ini"
DOT_MYPY_INI_FILENAME: str = ".mypy.ini"
ALL_MYPY_INI_FILENAMES: tuple[str, ...] = (MYPY_INI_FILENAME, DOT_MYPY_INI_FILENAME)
MYPY_INI_SECTION_NAME: str = "mypy"
MYPY_INI_MODULE_SECTION_PREFIX: str = "mypy-"
DOT_RUFF_TOML_FILENAME: str = ".ruff.toml"
RUFF_TOML_FILENAME: str = "ruff.toml"
ALL_RUFF_TOML_FILENAMES: tuple[str, ...] = (DOT_RUFF_TOML_FILENAME, RUFF_TOML_FILENAME)
ALL_MYPY_CONFIG_FILENAMES: tuple[str, ...] = (
    MYPY_INI_FILENAME,
    DOT_MYPY_INI_FILENAME,
    "pyproject.toml",
)
ALL_RUFF_CONFIG_FILENAMES: tuple[str, ...] = (
    DOT_RUFF_TOML_FILENAME,
    RUFF_TOML_FILENAME,
    "pyproject.toml",
)
CONFIG_FILE_ENCODING: str = "utf-8-sig"
