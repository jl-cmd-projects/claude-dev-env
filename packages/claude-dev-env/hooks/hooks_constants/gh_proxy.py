"""Shared client helpers for routing hook GitHub API reads and writes via the local daemon proxy."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

GH_PROXY_URL_ENV = "CDE_GH_PROXY_URL"
GITHUB_ACCEPT_HEADER = "application/vnd.github+json"
OPEN_PULL_HEAD_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/pulls?head={head}&state=open"
PULL_DETAIL_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/pulls/{number}"
COMMIT_CHECK_RUNS_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/commits/{sha}/check-runs?per_page=100"
COMMIT_STATUS_ENDPOINT_TEMPLATE = "/repos/{owner}/{repo}/commits/{sha}/status"
ALL_GIT_REMOTE_ORIGIN_COMMAND = ("git", "remote", "get-url", "origin")
ALL_GIT_CURRENT_BRANCH_COMMAND = ("git", "branch", "--show-current")


def proxy_base_url() -> str:
    """Return the normalized daemon proxy base URL when configured, else empty string."""
    return os.environ.get(GH_PROXY_URL_ENV, "").strip().rstrip("/")


def proxy_json_request(
    proxy_url: str,
    endpoint: str,
    timeout_seconds: float,
    payload: object | None = None,
) -> tuple[object | None, str]:
    """Send a JSON GET or POST request to the local GitHub proxy and return (body, error)."""
    normalized_path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
    headers = {"Accept": GITHUB_ACCEPT_HEADER}
    data: bytes | None = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"
    request = urllib.request.Request(
        f"{proxy_url}{normalized_path}",
        data=data,
        headers=headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as reply:
            return json.loads(reply.read()), ""
    except urllib.error.HTTPError as http_error:
        detail = http_error.read().decode("utf-8", errors="replace").strip()
        return None, detail or str(http_error)
    except TimeoutError:
        return None, ""
    except (OSError, urllib.error.URLError, ValueError) as proxy_error:
        return None, str(proxy_error)
