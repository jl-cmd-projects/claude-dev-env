"""Tests for CDE_GH_PROXY_URL routing across GitHub-calling Python hooks."""

from __future__ import annotations

import http.client
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parent
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))

from advisory import cleanup_label, owning_pull_request_note, pr_done_reminder
from blocking import followup_pr_dedupe, pull_request_size
from blocking.pull_request_openings import Opening
from hooks_constants import gh_api_budget, gh_proxy


def _start_stub_server(
    routes: dict[tuple[str, str], object],
    expected_token: str | None = None,
) -> tuple[HTTPServer, list[tuple[str, str, str, str]]]:
    seen: list[tuple[str, str, str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def _respond(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length).decode("utf-8") if length else ""
            token = self.headers.get("X-CDE-Proxy-Token") or ""
            seen.append((method, self.path, body, token))
            if expected_token is not None and token != expected_token:
                self.send_response(401)
                self.end_headers()
                return
            payload = routes.get((method, self.path))
            if payload is None:
                self.send_response(404)
                self.end_headers()
                return
            if isinstance(payload, tuple) and len(payload) == 2 and isinstance(payload[0], int):
                status, data = payload
                encoded = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)
                return
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            self._respond("GET")

        def do_POST(self) -> None:
            self._respond("POST")

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, seen


def test_gh_api_budget_queries_proxy_url_with_token(monkeypatch: pytest.MonkeyPatch) -> None:
    server, seen = _start_stub_server(
        {
            ("GET", "/rate_limit"): {
                "resources": {"core": {"limit": 5000, "used": 120, "reset": 9999}}
            }
        }
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("CDE_GH_PROXY_TOKEN", "local-secret-token")
        budget = gh_api_budget._queried_core_budget()
    finally:
        server.shutdown()
        server.server_close()
    assert budget is not None
    assert budget.limit == 5000
    assert budget.used == 120
    assert seen == [("GET", "/rate_limit", "", "local-secret-token")]


def test_proxy_json_request_unwraps_urlerror_timeout_and_http_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_timeout(_req: object, timeout: float = 0) -> None:
        raise urllib.error.URLError(TimeoutError(f"timed out after {timeout}"))

    monkeypatch.setattr(urllib.request, "urlopen", raise_timeout)
    assert gh_proxy.proxy_json_request("http://127.0.0.1:9999", "/rate_limit", 1.0) == (None, "")

    def raise_incomplete(_req: object, timeout: float = 0) -> None:
        raise http.client.IncompleteRead(b"part")

    monkeypatch.setattr(urllib.request, "urlopen", raise_incomplete)
    body, error = gh_proxy.proxy_json_request("http://127.0.0.1:9999", "/rate_limit", 1.0)
    assert body is None and "IncompleteRead" in error


def test_cleanup_label_routes_reads_and_posts_through_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, seen = _start_stub_server(
        {
            ("GET", "/repos/org/repo/commits/abc123/pulls"): [
                {"number": 42, "state": "open", "html_url": "https://github.com/org/repo/pull/42"}
            ],
            ("POST", "/repos/org/repo/issues/42/labels"): [{"name": "cleanup: ran"}],
        }
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        pulls, err = cleanup_label._run_gh_api("repos/org/repo/commits/abc123/pulls")
        assert err == "" and pulls and pulls[0]["number"] == 42
        labels, err2 = cleanup_label._run_gh_api(
            "repos/org/repo/issues/42/labels", "-f", "labels[]=cleanup: ran"
        )
        assert err2 == "" and labels and labels[0]["name"] == "cleanup: ran"
    finally:
        server.shutdown()
        server.server_close()
    assert seen[0][:2] == ("GET", "/repos/org/repo/commits/abc123/pulls")
    assert seen[1][:2] == ("POST", "/repos/org/repo/issues/42/labels")
    assert json.loads(seen[1][2]) == {"labels": ["cleanup: ran"]}


def test_followup_pr_dedupe_routes_through_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    server, seen = _start_stub_server(
        {("GET", "/repos/org/repo/pulls?state=open&per_page=100"): [{"number": 7, "title": "Fix"}]},
        expected_token="local-secret-token",
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setenv("CDE_GH_PROXY_TOKEN", "local-secret-token")
        pulls = followup_pr_dedupe.read_open_pull_requests("org", "repo")
    finally:
        server.shutdown()
        server.server_close()
    assert len(pulls) == 1 and pulls[0]["number"] == 7
    assert seen and seen[0][0] == "GET" and seen[0][1].startswith("/repos/org/repo/pulls")
    assert seen[0][3] == "local-secret-token"


def test_pr_done_reminder_probes_rest_via_proxy_with_pagination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page1_runs = [{"status": "completed", "conclusion": "success"} for _ in range(100)]
    page2_runs = [{"status": "completed", "conclusion": "failure"}]
    server, seen = _start_stub_server(
        {
            ("GET", "/repos/org/repo/pulls?head=org%3Afeat%2Ftest&state=open"): [{"number": 9}],
            ("GET", "/repos/org/repo/pulls/9"): {
                "number": 9,
                "html_url": "https://github.com/org/repo/pull/9",
                "draft": False,
                "labels": [{"name": "done"}],
                "mergeable": True,
                "mergeable_state": "clean",
                "head": {"sha": "deadbeef"},
            },
            ("GET", "/repos/org/repo/commits/deadbeef/check-runs?per_page=100&page=1"): {
                "check_runs": page1_runs
            },
            ("GET", "/repos/org/repo/commits/deadbeef/check-runs?per_page=100&page=2"): {
                "check_runs": page2_runs
            },
            ("GET", "/repos/org/repo/commits/deadbeef/status"): {"statuses": []},
        }
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(pr_done_reminder, "_origin_owner_repo", lambda _cwd: ("org", "repo"))
        monkeypatch.setattr(pr_done_reminder, "_current_branch", lambda _cwd: "feat/test")
        reminder = pr_done_reminder._probe_pull_request(".")
    finally:
        server.shutdown()
        server.server_close()
    assert reminder is not None
    assert "PR #9" in reminder
    assert "1 failing, 0 pending, 101 total" in reminder
    assert len(seen) == 5


def test_pr_done_reminder_returns_none_when_status_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, _seen = _start_stub_server(
        {
            ("GET", "/repos/org/repo/pulls?head=org%3Afeat%2Ftest&state=open"): [{"number": 9}],
            ("GET", "/repos/org/repo/pulls/9"): {
                "number": 9,
                "html_url": "https://github.com/org/repo/pull/9",
                "draft": False,
                "labels": [{"name": "done"}],
                "mergeable": True,
                "mergeable_state": "clean",
                "head": {"sha": "deadbeef"},
            },
            ("GET", "/repos/org/repo/commits/deadbeef/check-runs?per_page=100&page=1"): {
                "check_runs": [{"status": "completed", "conclusion": "success"}]
            },
            ("GET", "/repos/org/repo/commits/deadbeef/status"): (500, {"message": "boom"}),
        }
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(pr_done_reminder, "_origin_owner_repo", lambda _cwd: ("org", "repo"))
        monkeypatch.setattr(pr_done_reminder, "_current_branch", lambda _cwd: "feat/test")
        assert pr_done_reminder._probe_pull_request(".") is None
    finally:
        server.shutdown()
        server.server_close()


def test_owning_pull_request_note_routes_list_and_files_via_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, seen = _start_stub_server(
        {
            ("POST", "/graphql"): {
                "data": {
                    "repository": {
                        "pullRequests": {
                            "nodes": [
                                {
                                    "number": 12,
                                    "headRefName": "feat/a",
                                    "baseRefName": "main",
                                    "headRefOid": "abc",
                                    "isCrossRepository": False,
                                    "files": {"nodes": [{"path": "a.py"}]},
                                }
                            ]
                        }
                    }
                }
            },
            ("GET", "/repos/org/repo/pulls/12/files?per_page=100&page=1"): [
                {"filename": "extra.py", "previous_filename": "old.py"}
            ],
        }
    )
    opening = Opening("org/repo", "main", "feat/b", "", "", ".")
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(owning_pull_request_note, "read_allowance", lambda *_args: 5.0)
        listed = owning_pull_request_note._listed_requests(opening)
        assert 12 in listed and listed[12]["headRefName"] == "feat/a"
        paths = owning_pull_request_note._all_paths_of(
            opening,
            {"number": 12, "files": [{"path": f"f{i}.py"} for i in range(100)]},
        )
        assert "extra.py" in paths and "old.py" in paths
    finally:
        server.shutdown()
        server.server_close()
    assert any(entry[:2] == ("POST", "/graphql") for entry in seen)
    graphql_body = next(entry[2] for entry in seen if entry[:2] == ("POST", "/graphql"))
    assert "PullRequestOrderField!" in graphql_body
    assert "IssueOrderField!" not in graphql_body
    assert any(
        entry[:2] == ("GET", "/repos/org/repo/pulls/12/files?per_page=100&page=1") for entry in seen
    )


def test_owning_pull_request_note_handles_null_graphql_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, _seen = _start_stub_server(
        {("POST", "/graphql"): {"data": None, "errors": [{"message": "bad variable"}]}}
    )
    opening = Opening("org/repo", "main", "feat/b", "", "", ".")
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(owning_pull_request_note, "read_allowance", lambda *_args: 5.0)
        assert owning_pull_request_note._listed_requests(opening) == {}
    finally:
        server.shutdown()
        server.server_close()


def test_pull_request_size_routes_default_branch_and_view_via_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server, seen = _start_stub_server(
        {
            ("GET", "/repos/org/repo"): {"default_branch": "trunk"},
            ("GET", "/repos/org/repo/pulls?head=org%3Afeat%2Fcurrent&state=open"): [{"number": 7}],
            ("GET", "/repos/org/repo/pulls/7"): {
                "html_url": "https://github.com/org/repo/pull/7",
                "base": {"ref": "main"},
                "head": {"ref": "feat/x"},
                "body": "",
                "additions": 10,
                "deletions": 2,
            },
            ("GET", "/repos/org/repo/pulls/7/files?per_page=100&page=1"): [
                {"filename": "x.py", "additions": 10, "deletions": 2}
            ],
        }
    )
    opening = Opening("org/repo", "trunk", "feat/x", "", "", ".")
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        assert pull_request_size._is_default_branch(opening) is True
        proxy_url = f"http://127.0.0.1:{server.server_port}"
        view = pull_request_size._proxy_pull_view(proxy_url, ["7", "-R", "org/repo"], ".")
        assert view is not None and view["baseRefName"] == "main"
        assert view["files"] == [{"path": "x.py", "additions": 10, "deletions": 2}]
        assert pull_request_size._owner_repo_from_selector_or_origin(["--repo=org/repo"], ".") == ("org", "repo")
        assert pull_request_size._owner_repo_from_selector_or_origin(["-Rorg/repo"], ".") == ("org", "repo")
        assert pull_request_size._owner_repo_from_selector_or_origin(["--repo", "github.com/org/repo"], ".") == ("org", "repo")
        assert pull_request_size._selector_pull_number(["https://github.com/org/repo/pull/7?foo=1"]) == 7
        monkeypatch.setattr(pull_request_size, "read", lambda *_args: "feat/current")
        branch_view = pull_request_size._proxy_pull_view(proxy_url, ["-Rorg/repo"], ".")
        assert branch_view is not None and branch_view["baseRefName"] == "main"
        assert pull_request_size._viewed_reason({"url": "", "files": []}, ".") is None
    finally:
        server.shutdown()
        server.server_close()
    assert any(entry[:2] == ("GET", "/repos/org/repo") for entry in seen)
    assert any(entry[:2] == ("GET", "/repos/org/repo/pulls/7") for entry in seen)
