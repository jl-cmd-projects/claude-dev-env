"""Build a temporary eval root for Claude web imports and write saved events pages from the committed fixture page."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from harness_suites.config.constants import EVAL_ROOT, SUITE_DIRECTORY
from harness_suites.fixture_archive import fixture_archive_sha256
from trial_support.suite_run import SuiteSeams
from trial_support.tests.suite_runs import (
    SYNTHETIC_ACCOUNT_DIGEST,
    answer_grader,
    build_suite_eval_root,
)
from trial_support.web_suite_run import WebRequest

WEB_EVENTS_FIXTURE = (
    EVAL_ROOT
    / "harness_extractors"
    / "tests"
    / "fixtures"
    / "claude_web_session_events.json"
)
FIXTURE_SESSION = "session-fixture-1"
FIXTURE_STEP = 3
INIT_SEQUENCE = 10
PROMPT_SEQUENCE = 11
RESULT_SEQUENCE = 30
RESOLVE_PROMPT_START = "In this project, the settlement dispatcher retries"


def build_web_eval_root(root: Path) -> Path:
    """Write the suite eval root, the web tasks file, and a web suite file whose archive prefix fits its fixture."""
    build_suite_eval_root(root)
    shutil.copyfile(
        SUITE_DIRECTORY / "claude_web_tasks.json",
        root / "harness_suites" / "claude_web_tasks.json",
    )
    all_suite_fields = json.loads(
        (SUITE_DIRECTORY / "claude_web.json").read_text(encoding="utf-8")
    )
    all_suite_fields["fixture_archive_sha256_prefix"] = fixture_archive_sha256(
        root / "fixture"
    )[:12]
    (root / "harness_suites" / "claude_web.json").write_text(
        json.dumps(all_suite_fields, indent=2) + "\n", encoding="utf-8"
    )
    return root


def _payload(
    all_page_fields: dict[str, object], sequence_number: int
) -> dict[str, object]:
    all_entries = all_page_fields["data"]
    assert isinstance(all_entries, list)
    for each_entry in all_entries:
        if each_entry["sequence_num"] == str(sequence_number):
            return each_entry["payload"]
    raise AssertionError(f"no entry {sequence_number}")


def fixture_page() -> dict[str, object]:
    """Return the decoded committed events page."""
    decoded_page = json.loads(WEB_EVENTS_FIXTURE.read_text(encoding="utf-8"))
    assert isinstance(decoded_page, dict)
    return decoded_page


def capture_page(
    task_prompt: str,
    final_message: str = "Traced it.\nANSWER: 6",
    session_identity: str = FIXTURE_SESSION,
) -> dict[str, object]:
    """Return the fixture page with its prompt, final message and session replaced."""
    all_page_fields = fixture_page()
    prompt_message = _payload(all_page_fields, PROMPT_SEQUENCE)["message"]
    assert isinstance(prompt_message, dict)
    prompt_message["content"] = [{"type": "text", "text": task_prompt}]
    _payload(all_page_fields, RESULT_SEQUENCE)["result"] = final_message
    page_text = json.dumps(all_page_fields).replace(FIXTURE_SESSION, session_identity)
    return json.loads(page_text)


def without_memory_server(all_page_fields: dict[str, object]) -> dict[str, object]:
    """Return the page with the memory server left out of its init event's ``mcp_servers``."""
    init_payload = _payload(all_page_fields, INIT_SEQUENCE)
    all_servers = init_payload["mcp_servers"]
    assert isinstance(all_servers, list)
    init_payload["mcp_servers"] = [
        each_server for each_server in all_servers if each_server["name"] != "memory"
    ]
    return all_page_fields


def approve_arm(root: Path, arm_name: str) -> None:
    """Set one arm's ``run_approved`` to true in the eval root's web suite file."""
    suite_path = root / "harness_suites" / "claude_web.json"
    all_suite_fields = json.loads(suite_path.read_text(encoding="utf-8"))
    for each_arm in all_suite_fields["arms"]:
        if each_arm["arm"] == arm_name:
            each_arm["run_approved"] = True
    suite_path.write_text(
        json.dumps(all_suite_fields, indent=2) + "\n", encoding="utf-8"
    )


def write_capture(destination: Path, all_page_fields: dict[str, object]) -> Path:
    """Write a page as the saved capture file."""
    destination.write_text(json.dumps(all_page_fields), encoding="utf-8")
    return destination


def task_prompt(root: Path, task_id: str) -> str:
    """Return one task's prompt from the eval root's tasks file or web tasks file."""
    for each_path in (
        root / "tasks.json",
        root / "harness_suites" / "claude_web_tasks.json",
    ):
        for each_task in json.loads(each_path.read_text(encoding="utf-8"))["tasks"]:
            if each_task["task_id"] == task_id:
                return str(each_task["prompt"])
    raise AssertionError(f"no task {task_id}")


def web_seams() -> SuiteSeams:
    """Return seams with the answer grader, a fixed checkout commit and a fixed clock; no CLI seam is called."""

    def refuse_call(*all_arguments: object) -> None:
        raise AssertionError(f"a web import called a CLI seam with {all_arguments}")

    return SuiteSeams(
        launcher_factory=refuse_call,
        grader=answer_grader,
        version_probe=refuse_call,
        user_config_reader=refuse_call,
        pinned_user_config=refuse_call,
        executable_words=refuse_call,
        source_check=lambda eval_root: "c" * 40,
        sleep=refuse_call,
        clock=lambda: datetime(2026, 12, 6, tzinfo=timezone.utc),
    )


def web_request(
    root: Path,
    capture_path: Path | None = None,
    arm_name: str | None = "baseline",
    task_id: str | None = "resolve-retry-budget",
    account_digest: str | None = SYNTHETIC_ACCOUNT_DIGEST,
) -> WebRequest:
    """Return an import request at the fixture page's ladder step."""
    lock_directory = root.parent / f"{root.name}-locks"
    lock_directory.mkdir(exist_ok=True)
    return WebRequest(
        root,
        FIXTURE_STEP,
        () if arm_name is None else (arm_name,),
        task_id,
        20261205,
        account_digest,
        capture_path,
        lock_directory,
    )
