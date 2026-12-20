from __future__ import annotations

import importlib.util
import logging
import sys
from pathlib import Path

_LOGGER = logging.getLogger(__name__)

_CONSTANTS_PATH = Path(__file__).resolve().parent.parent / "config" / "pr_description_constants.py"
_CONSTANTS_SPEC = importlib.util.spec_from_file_location("pr_description_constants", _CONSTANTS_PATH)
assert _CONSTANTS_SPEC and _CONSTANTS_SPEC.loader
_CONSTANTS_MODULE = importlib.util.module_from_spec(_CONSTANTS_SPEC)
_CONSTANTS_SPEC.loader.exec_module(_CONSTANTS_MODULE)


def _classify_missing_marker(body: str, marker: str) -> str:
    if marker in body:
        return f"Marker out of order: {marker}"
    return f"Missing required marker: {marker}"


def check_pr_description(body: str) -> list[str]:
    """Validate that a pull request body contains all required markers in order.

    Args:
        body: Raw markdown body text of the pull request.

    Returns:
        A list of error messages describing any missing or out-of-order markers.
    """
    errors: list[str] = []
    position = 0
    for each_marker in _CONSTANTS_MODULE.ALL_REQUIRED_MARKERS:
        found = body.find(each_marker, position)
        if found == -1:
            errors.append(_classify_missing_marker(body, each_marker))
            continue
        position = found + len(each_marker)
    return errors


def main() -> int:
    """Read a pull request body from stdin and report missing or misordered markers.

    Returns:
        Zero when every required marker appears in order, or one on validation failure.
    """
    body = sys.stdin.buffer.read().decode("utf-8-sig")
    errors = check_pr_description(body)
    if errors:
        logging.basicConfig(stream=sys.stderr, format="%(message)s", level=logging.ERROR)
        for each_error in errors:
            _LOGGER.error("%s", each_error)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
