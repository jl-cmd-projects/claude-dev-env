"""Constants for the hook that labels a pull request from its cleanup record."""

from __future__ import annotations

import re

CLEANUP_LABEL_FIELD: str = "labels[]=cleanup: ran"
LABEL_ERROR_KEY: str = "label_error"
LABELED_PULL_REQUEST_KEY: str = "labeled_pull_request"
PULL_REQUEST_COMMAND_PATTERN: re.Pattern[str] = re.compile(r"\b(?:gh|push|pull_request)\b")
RECORD_FILE_GLOB: str = "*.json"
RECORDED_AT_FORMAT: str = "%Y-%m-%dT%H:%M:%SZ"
MAXIMUM_PENDING_RECORD_AGE_SECONDS: int = 7 * 24 * 60 * 60
GH_API_TIMEOUT_SECONDS: int = 15
OVERALL_BUDGET_SECONDS: int = 35
MAXIMUM_RECORDS_PER_CALL: int = 3
COMMIT_PULLS_ENDPOINT_TEMPLATE: str = "repos/{repository}/commits/{commit}/pulls"
ISSUE_LABELS_ENDPOINT_TEMPLATE: str = "repos/{repository}/issues/{number}/labels"
NOTE_SEPARATOR: str = "\n"
LABEL_ADDED_TEMPLATE: str = (
    'Added the "cleanup: ran" label to {url} from the cleanup record {record}.'
)
LABEL_REFUSED_TEMPLATE: str = 'Could not add the "cleanup: ran" label to {url}: {error}'
