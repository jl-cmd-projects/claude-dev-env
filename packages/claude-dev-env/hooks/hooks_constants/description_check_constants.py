"""Constants for the pull request description check."""

MARKER_FILE_NAME = "config/pr_description_constants.py"
MARKER_LIST_NAME = "ALL_REQUIRED_MARKERS"
MARKER_FILE_ENCODING = "utf-8"
MAXIMUM_MARKER_FILE_BYTES = 65536
MAXIMUM_MARKER_COUNT = 20
ALL_KNOWN_MARKERS = frozenset(
    {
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
    }
)
UNKNOWN_MARKER_TEMPLATE = "number {number} in {marker_file}"
FINDING_SEPARATOR = "; "
MISSING_MARKER_TEMPLATE = "Missing required marker: {marker}"
MISORDERED_MARKER_TEMPLATE = "Marker out of order: {marker}"
DESCRIPTION_REASON_TEMPLATE = (
    "This pull request body lacks what {marker_file} in this repository requires, and its pull request"
    " check would fail: {findings}."
    " Fix the body file in an earlier call, then open the pull request again."
)
UNREAD_BODY_REASON_TEMPLATE = (
    "This repository requires the markers in {marker_file} in every pull request body, and this call"
    " sends a body the hook cannot read. Write a body file in an earlier call and pass its literal path."
)
