"""Tests for CDE_GH_PROXY_URL routing across GitHub-calling Python hooks."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parent
if str(_HOOKS_DIR) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIR))

from advisory import cleanup_label, pr_done_reminder
from blocking import followup_pr_dedupe
from hooks_constants import gh_api_budget


def _start_stub_server(
    routes: dict[tuple[str, str], object],
) -> tuple[HTTPServer, list[tuple[str, str, str]]]:
    seen: list[tuple[str, str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def _respond(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length).decode("utf-8") if length else ""
            seen.append((method, self.path, body))
            payload = routes.get((method, self.path))
            if payload is None:
                self.send_response(404)
                self.end_headers()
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


def test_gh_api_budget_queries_proxy_url(monkeypatch: pytest.MonkeyPatch) -> None:
    server, seen = _start_stub_server(
        {
            ("GET", "/rate_limit"): {
                "resources": {"core": {"limit": 5000, "used": 120, "reset": 9999}}
            }
        }
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        budget = gh_api_budget._queried_core_budget()
    finally:
        server.shutdown()
        server.server_close()
    assert budget is not None
    assert budget.limit == 5000
    assert budget.used == 120
    assert seen == [("GET", "/rate_limit", "")]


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
        {("GET", "/repos/org/repo/pulls?state=open&per_page=100"): [{"number": 7, "title": "Fix"}]}
    )
    try:
        monkeypatch.setenv("CDE_GH_PROXY_URL", f"http://127.0.0.1:{server.server_port}")
        pulls = followup_pr_dedupe.read_open_pull_requests("org", "repo")
    finally:
        server.shutdown()
        server.server_close()
    assert len(pulls) == 1 and pulls[0]["number"] == 7
    assert seen and seen[0][0] == "GET" and seen[0][1].startswith("/repos/org/repo/pulls")


def test_pr_done_reminder_probes_rest_via_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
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
            ("GET", "/repos/org/repo/commits/deadbeef/check-runs?per_page=100"): {
                "check_runs": [{"status": "completed", "conclusion": "success"}]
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
    assert "MERGEABLE" in reminder
    assert len(seen) == 4
