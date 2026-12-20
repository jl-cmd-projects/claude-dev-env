from __future__ import annotations

import sys

REQUIRED_MARKERS: tuple[str, ...] = (
    "## What this does",
    "```mermaid",
    "<details><summary>Full detail</summary>",
    "## What changed",
    "## Existing work",
    "## Proof in practice",
    "## Risk",
    "## How to revert",
    "</details>",
    "## Request",
)


def check_pr_description(body: str) -> list[str]:
    errors: list[str] = []
    position = 0
    for marker in REQUIRED_MARKERS:
        found = body.find(marker, position)
        if found == -1:
            if marker in body:
                errors.append(f"Marker out of order: {marker}")
            else:
                errors.append(f"Missing required marker: {marker}")
            continue
        position = found + len(marker)
    return errors


def main() -> int:
    body = sys.stdin.buffer.read().decode("utf-8-sig")
    errors = check_pr_description(body)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
