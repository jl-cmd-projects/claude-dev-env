"""Keep command-line output printable on a console whose code page lacks a character.

A Windows run without ``PYTHONUTF8`` writes redirected standard output in the
ANSI code page, such as cp1252. A path or name outside it would raise
``UnicodeEncodeError`` mid-run. Standard error already escapes such characters.
"""

from __future__ import annotations

import io
import sys

from token_table_support.config.constants import STDOUT_ENCODE_ERRORS


def escape_unencodable_stdout() -> None:
    """Make standard output write each unencodable character as a backslash escape."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors=STDOUT_ENCODE_ERRORS)
