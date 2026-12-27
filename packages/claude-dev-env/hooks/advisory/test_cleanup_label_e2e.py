"""End-to-end test for cleanup_label.py with a stand-in gh on PATH."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS_DIRECTORY = Path(__file__).resolve().parent.parent
if str(_HOOKS_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_HOOKS_DIRECTORY))

from advisory import cleanup_label
_PULL_REQUEST_URL = "https://github.com/acme/widgets/pull/42"
_GH_STAND_IN = """import json, os, pathlib, sys
state = pathlib.Path(os.environ["GH_STATE"])
with (state / "calls").open("a") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
if "/labels" in sys.argv[2] and (state / "refuse").exists():
    sys.exit("HTTP 403: Resource not accessible")
if "/labels" in sys.argv[2] or "/absent/" in sys.argv[2] or not (state / "opened").exists():
    print("[]")
else:
    print(json.dumps([{"number": 51, "state": "open", "html_url": "stacked"},
                      {"number": 12, "state": "closed", "html_url": "merged"},
                      {"number": 42, "state": "open",
                       "html_url": "https://github.com/acme/widgets/pull/42"}]))
"""


@pytest.fixture
def home_with_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a home that holds one written cleanup record, with a stand-in gh on PATH."""
    program_directory = tmp_path / "bin"
    program_directory.mkdir()
    (program_directory / "gh.py").write_text(_GH_STAND_IN, encoding="utf-8")
    gh_path = program_directory / "gh"
    gh_path.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{program_directory}/gh.py" "$@"\n', encoding="utf-8"
    )
    gh_path.chmod(0o755)
    if os.name == "nt":
        (program_directory / "gh.cmd").write_text(
            f'@"{sys.executable}" "{program_directory}\\gh.py" %*\r\n', encoding="utf-8"
        )
    monkeypatch.setenv("PATH", f"{program_directory}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("GH_STATE", str(tmp_path))
    repository = tmp_path / "repo"
    git = ["git", "-C", str(repository), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q", "-b", "main", str(repository)], check=True)
    subprocess.run(
        [*git, "remote", "add", "origin", "https://github.com/acme/widgets.git"], check=True
    )
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "base"], check=True)
    subprocess.run([*git, "checkout", "-q", "-b", "work"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "work"], check=True)
    gate_script = _HOOKS_DIRECTORY / "git-hooks" / "cleanup_push_gate.py"
    subprocess.run(
        [
            sys.executable,
            str(gate_script),
            "write-record",
            "--repo",
            str(repository),
            "--mode",
            "targeted-mode",
            "--lanes",
            "speed-focused",
            "--pass1-summary",
            "speed pass",
        ],
        check=True,
    )
    return tmp_path


def _run_dispatcher(command: str) -> str:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": {}}
    completed = subprocess.run(
        [sys.executable, str(_HOOKS_DIRECTORY / "blocking" / "bash_post_call_dispatcher.py")],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
    )
    return completed.stdout


def test_label_waits_for_the_pull_request_then_lands_once(home_with_record: Path) -> None:
    calls_path = home_with_record / "calls"
    _run_dispatcher("ls")
    assert not calls_path.exists()

    _run_dispatcher("gh api user")
    assert "/labels" not in calls_path.read_text(encoding="utf-8")

    (home_with_record / "opened").touch()
    (home_with_record / "refuse").touch()
    assert "HTTP 403" in _run_dispatcher("gh api user")
    assert _run_dispatcher("gh api user") == ""

    (home_with_record / "refuse").unlink()
    calls_path.unlink()
    assert _PULL_REQUEST_URL in _run_dispatcher("gh api user")
    _run_dispatcher("gh api user")

    all_calls = calls_path.read_text(encoding="utf-8").splitlines()
    assert len(all_calls) == 2
    assert all_calls[1] == "api repos/acme/widgets/issues/42/labels -f labels[]=cleanup: ran"
    (record_path,) = (home_with_record / ".claude" / "cleanup-full-mode").glob("*.json")
    assert f'"labeled_pull_request": "{_PULL_REQUEST_URL}"' in record_path.read_text(
        encoding="utf-8"
    )


def test_records_with_no_pull_request_do_not_starve_a_later_one(home_with_record: Path) -> None:
    record_directory = home_with_record / ".claude" / "cleanup-full-mode"
    (record_path,) = record_directory.glob("*.json")
    absent_record = {**json.loads(record_path.read_bytes()), "commit": "absent"}
    for each_name in ("one", "two", "three"):
        absent_path = record_directory / f"{each_name}.json"
        absent_path.write_text(json.dumps(absent_record), encoding="utf-8")
        os.utime(absent_path, (1, 1))
    (home_with_record / "opened").touch()

    assert _run_dispatcher("gh api user") == ""
    assert _PULL_REQUEST_URL in _run_dispatcher("gh api user")


@pytest.mark.parametrize("broken_text", ["null", '{"repository": "acme/widgets"}'])
def test_a_broken_record_does_not_stop_the_others(
    home_with_record: Path, broken_text: str
) -> None:
    record_directory = home_with_record / ".claude" / "cleanup-full-mode"
    (record_directory / "broken.json").write_text(broken_text, encoding="utf-8")
    (home_with_record / "opened").touch()

    assert _PULL_REQUEST_URL in _run_dispatcher("gh api user")


def test_overall_budget_stops_starting_new_gh_api_calls(
    home_with_record: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    record_directory = home_with_record / ".claude" / "cleanup-full-mode"
    (record_path,) = record_directory.glob("*.json")
    (record_directory / "second.json").write_bytes(record_path.read_bytes())
    (home_with_record / "opened").touch()
    calls_path = home_with_record / "calls"
    budget_over = float(cleanup_label.OVERALL_BUDGET_SECONDS + 1)
    monkeypatch.setattr(cleanup_label.time, "monotonic", lambda: budget_over if calls_path.exists() else 0.0)
    monkeypatch.setattr(cleanup_label.sys, "stdin", io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh api user"}})))
    cleanup_label.main()
    assert capsys.readouterr().out == ""
    assert len(calls_path.read_text(encoding="utf-8").splitlines()) == 1
    assert "label_error" not in json.loads(record_path.read_text(encoding="utf-8"))
