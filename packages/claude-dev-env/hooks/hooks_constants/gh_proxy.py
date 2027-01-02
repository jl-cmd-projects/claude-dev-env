"""Shared client helpers for routing hook GitHub API reads and writes via the local daemon proxy."""

from __future__ import annotations

import json
import os
import re
import subprocess
from typing import TYPE_CHECKING

from hooks_constants.subprocess_window import hidden_window_creation_flags

if TYPE_CHECKING:
    import urllib.request

GH_PROXY_URL_ENV = "CDE_GH_PROXY_URL"
GH_PROXY_TOKEN_ENV = "CDE_GH_PROXY_TOKEN"
LOCAL_PROXY_HEADER = "X-CDE-Proxy-Token"
GITHUB_ACCEPT_HEADER = "application/vnd.github+json"
CHECK_RUNS_PAGE_SIZE = 100
MAX_PAGINATION_PAGES = 10
DEFAULT_PROXY_TIMEOUT_SECONDS = 5.0
ALL_GRAPHQL_ORDER_SPECS = (
    ("CREATED_AT", "DESC"),
    ("UPDATED_AT", "DESC"),
    ("CREATED_AT", "ASC"),
)
OPEN_PULL_HEAD_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/pulls?head={head}&state=open"
PULL_DETAIL_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/pulls/{number}"
PULL_FILES_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/pulls/{number}/files?per_page=100&page={page}"
REPO_DETAIL_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}"
COMMIT_CHECK_RUNS_ENDPOINT_TEMPLATE = (
    "/repos/{owner}/{repo}/commits/{sha}/check-runs?per_page=100&page={page}"
)
COMMIT_STATUS_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/commits/{sha}/status"
ALL_GIT_REMOTE_ORIGIN_COMMAND = ("git", "remote", "get-url", "origin")
ALL_GIT_CURRENT_BRANCH_COMMAND = ("git", "branch", "--show-current")
GITHUB_REMOTE_SLUG_PATTERN = re.compile(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


def proxy_base_url() -> str:
    """Return the normalized daemon proxy base URL when configured, else empty string."""
    return os.environ.get(GH_PROXY_URL_ENV, "").strip().rstrip("/")


def proxy_request_headers() -> dict[str, str]:
    """Return Accept plus the local proxy authentication header when configured."""
    headers = {"Accept": GITHUB_ACCEPT_HEADER}
    proxy_token = os.environ.get(GH_PROXY_TOKEN_ENV, "").strip()
    if proxy_token:
        headers[LOCAL_PROXY_HEADER] = proxy_token
    return headers


def origin_owner_repo(cwd: str | None, timeout_seconds: float = 5.0) -> tuple[str, str] | None:
    """Return (owner, repo) parsed from ``git remote get-url origin`` inside ``cwd``."""
    try:
        completed = subprocess.run(
            list(ALL_GIT_REMOTE_ORIGIN_COMMAND),
            cwd=cwd or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
            creationflags=hidden_window_creation_flags(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    match = GITHUB_REMOTE_SLUG_PATTERN.search(completed.stdout.strip())
    return (match.group(1), match.group(2)) if match is not None else None


def _build_proxy_request(
    proxy_url: str, endpoint: str, payload: object | None
) -> urllib.request.Request:
    import urllib.request

    normalized_path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    headers = proxy_request_headers()
    if payload is None:
        return urllib.request.Request(f"{proxy_url}{normalized_path}", headers=headers, method="GET")
    headers["Content-Type"] = "application/json"
    return urllib.request.Request(
        f"{proxy_url}{normalized_path}",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )


def proxy_json_request(
    proxy_url: str,
    endpoint: str,
    timeout_seconds: float,
    payload: object | None = None,
) -> tuple[object | None, str]:
    """Send a JSON GET or POST request to the local GitHub proxy and return (body, error)."""
    import http.client
    import urllib.error
    import urllib.request

    request = _build_proxy_request(proxy_url, endpoint, payload)
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as reply:
            return json.loads(reply.read()), ""
    except urllib.error.HTTPError as http_error:
        detail = http_error.read().decode("utf-8", errors="replace").strip()
        return None, detail or str(http_error)
    except TimeoutError:
        return None, ""
    except urllib.error.URLError as url_error:
        if isinstance(url_error.reason, TimeoutError):
            return None, ""
        return None, str(url_error)
    except (OSError, http.client.HTTPException, ValueError) as proxy_error:
        return None, str(proxy_error)
