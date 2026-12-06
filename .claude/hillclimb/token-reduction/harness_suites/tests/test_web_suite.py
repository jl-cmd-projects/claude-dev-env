"""Check the committed Claude web suite, its web-only answer task, the fixture archive, and the web suite loader's rules."""

from __future__ import annotations

import copy
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from harness_suites.config.constants import (
    CLAUDE_WEB_SUITE_PATH,
    CLAUDE_WEB_TASKS_PATH,
    FIXTURE_DIRECTORY,
    TASKS_PATH,
)
from harness_suites.fixture_archive import build_fixture_archive, fixture_archive_sha256
from harness_suites.suite import SuiteRunFatal
from harness_suites.web_suite import load_answer_tasks, load_web_suite, parse_web_suite
from trial_support.definitions import load_tasks
from trial_support.fixture_tree import fixture_tree_hash
from trial_support.provenance import grader_source_paths

SETTLEMENT_LINE_PATTERN = re.compile(
    r"merchant=(\S+) attempt=\d+ status=(\S+) code=\S+ amount_cents=(\d+)$"
)


def _web_document() -> dict[str, object]:
    document = json.loads(CLAUDE_WEB_SUITE_PATH.read_text(encoding="utf-8"))
    assert isinstance(document, dict)
    return document


def _arms(document: dict[str, object]) -> list[dict[str, object]]:
    all_arms = document["arms"]
    assert isinstance(all_arms, list)
    return all_arms


def _parse(document: dict[str, object]) -> object:
    return parse_web_suite(document, "claude_web.json", 1, load_answer_tasks())


def should_load_the_committed_web_suite_on_each_ladder_step() -> None:
    all_expected_steps = [
        ("claude-sonnet-5-5", "medium"),
        ("claude-opus-5-5", "medium"),
        ("claude-fable-5-2", "high"),
    ]
    for each_step_number, each_expected in enumerate(all_expected_steps, start=1):
        suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, each_step_number)
        assert (suite.model, suite.reasoning_effort) == each_expected
    suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, 1)
    assert (suite.account_route, suite.max_turns, suite.max_capture_events) == (
        "signed-in",
        1,
        200,
    )
    assert suite.trials_per_task_per_arm == 5
    with pytest.raises(SuiteRunFatal, match="no step"):
        load_web_suite(CLAUDE_WEB_SUITE_PATH, 4)


def should_run_baseline_and_all_off_now_and_hold_the_single_setting_arms() -> None:
    suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, 1)
    assert [each_arm.arm for each_arm in suite.arms if each_arm.is_run_approved] == [
        "baseline",
        "all-off",
    ]
    assert suite.arm_named("baseline").all_settings == ()
    assert dict(suite.arm_named("all-off").all_settings) == {
        "memory": "off",
        "web_search": "off",
        "connectors": "off",
    }
    assert {
        each_arm.arm for each_arm in suite.arms if not each_arm.is_run_approved
    } == {
        "no-memory",
        "no-web-search",
        "no-connectors",
    }


def should_run_the_four_shared_answer_tasks_and_sum_settled_cents() -> None:
    suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, 1)
    all_shared_answer_ids = {
        each_task.task_id
        for each_task in load_tasks(TASKS_PATH)
        if each_task.kind == "answer"
    }
    assert set(suite.task_ids) == all_shared_answer_ids | {"sum-settled-cents"}


def should_hold_the_ground_truth_the_fixture_log_gives_for_sum_settled_cents() -> None:
    task = load_answer_tasks()["sum-settled-cents"]
    settled_total = 0
    for each_line in (
        (FIXTURE_DIRECTORY / "logs" / "dispatch.log")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        match = SETTLEMENT_LINE_PATTERN.search(each_line)
        if (
            match is not None
            and match.group(1) == "m-0505"
            and match.group(2) == "SETTLED"
        ):
            settled_total += int(match.group(3))
    assert task.all_fields["accepted_answers"] == [str(settled_total)] == ["12292288"]
    assert "m-0505" in task.prompt and "SETTLED" in task.prompt


def should_keep_the_web_task_outside_the_grader_files() -> None:
    assert CLAUDE_WEB_TASKS_PATH != TASKS_PATH
    assert "sum-settled-cents" not in {
        each_task.task_id for each_task in load_tasks(TASKS_PATH)
    }
    all_grader_files = {each_path.resolve() for each_path in grader_source_paths()}
    all_suite_files = {
        each_path.resolve() for each_path in CLAUDE_WEB_TASKS_PATH.parent.rglob("*") if each_path.is_file()
    }
    assert not all_grader_files & all_suite_files


def should_build_the_fixture_archive_the_suite_pre_registers() -> None:
    suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, 1)
    assert fixture_archive_sha256(FIXTURE_DIRECTORY).startswith(
        suite.fixture_archive_sha256_prefix
    )
    with zipfile.ZipFile(
        io.BytesIO(build_fixture_archive(FIXTURE_DIRECTORY))
    ) as archive:
        all_names = archive.namelist()
        assert "fixture/logs/dispatch.log" in all_names
        assert all(each_name.startswith("fixture/") for each_name in all_names)
        assert {each_entry.date_time for each_entry in archive.infolist()} == {
            (2026, 1, 1, 0, 0, 0)
        }
        assert {each_entry.compress_type for each_entry in archive.infolist()} == {
            zipfile.ZIP_STORED
        }


@pytest.mark.parametrize("platform_name", ["win32", "linux", "darwin"])
def should_build_the_same_fixture_archive_on_every_platform(
    monkeypatch: pytest.MonkeyPatch, platform_name: str
) -> None:
    monkeypatch.setattr(zipfile.sys, "platform", platform_name)
    suite = load_web_suite(CLAUDE_WEB_SUITE_PATH, 1)
    assert fixture_archive_sha256(FIXTURE_DIRECTORY).startswith(suite.fixture_archive_sha256_prefix)


def should_leave_what_the_fixture_hash_skips_out_of_the_fixture_archive(tmp_path: Path) -> None:
    fixture_copy = tmp_path / "fixture"
    (fixture_copy / "pkg" / "__pycache__").mkdir(parents=True)
    (fixture_copy / ".pytest_cache").mkdir()
    (fixture_copy / "pkg" / "a.py").write_bytes(b"x = 1\n")
    (fixture_copy / "pkg" / "__pycache__" / "a.cpython-313.pyc").write_bytes(b"\x00")
    (fixture_copy / "pkg" / "b.pyc").write_bytes(b"\x00")
    (fixture_copy / ".pytest_cache" / "README.md").write_bytes(b"cache\n")
    with zipfile.ZipFile(io.BytesIO(build_fixture_archive(fixture_copy))) as archive:
        assert archive.namelist() == ["fixture/pkg/a.py"]
    assert fixture_tree_hash(fixture_copy) == fixture_tree_hash(_only_tracked_copy(tmp_path / "plain", b"x = 1\n"))


def _only_tracked_copy(fixture_copy: Path, module_bytes: bytes) -> Path:
    (fixture_copy / "pkg").mkdir(parents=True)
    (fixture_copy / "pkg" / "a.py").write_bytes(module_bytes)
    return fixture_copy


def should_refuse_an_edit_task() -> None:
    document = _web_document()
    all_task_ids = document["task_ids"]
    assert isinstance(all_task_ids, list)
    document["task_ids"] = [*all_task_ids, "fix-window-off-by-one"]
    with pytest.raises(SuiteRunFatal, match="not answer tasks"):
        _parse(document)


def should_refuse_a_baseline_that_sets_a_setting() -> None:
    document = _web_document()
    _arms(document)[0]["settings"] = {"memory": "off"}
    with pytest.raises(SuiteRunFatal, match="keeps the account's settings"):
        _parse(document)


def should_refuse_a_setting_outside_the_known_toggles() -> None:
    document = _web_document()
    _arms(document)[1]["settings"] = {"artifacts": "off"}
    with pytest.raises(SuiteRunFatal, match="each key must be one of"):
        _parse(document)


def should_refuse_two_arms_with_the_same_settings() -> None:
    document = _web_document()
    duplicate = copy.deepcopy(_arms(document)[2])
    duplicate["arm"] = "memory-off-again"
    _arms(document).append(duplicate)
    with pytest.raises(SuiteRunFatal, match="same settings"):
        _parse(document)


def should_refuse_a_suite_where_no_treatment_runs() -> None:
    document = _web_document()
    for each_arm in _arms(document)[1:]:
        each_arm["run_approved"] = False
    with pytest.raises(SuiteRunFatal, match="treatment arm that runs"):
        _parse(document)


@pytest.mark.parametrize("prefix", ["09a15e02e81", "09A15E02E818", "09a15e02e81z"])
def should_refuse_a_malformed_archive_prefix(prefix: str) -> None:
    document = _web_document()
    document["fixture_archive_sha256_prefix"] = prefix
    with pytest.raises(SuiteRunFatal, match="lowercase hex"):
        _parse(document)


def should_refuse_a_web_task_that_repeats_a_shared_task(tmp_path: Path) -> None:
    web_tasks_path = tmp_path / "claude_web_tasks.json"
    web_tasks_path.write_text(
        json.dumps(
            {
                "tasks": [
                    {
                        "task_id": "Count-Limit-Failures",
                        "kind": "answer",
                        "prompt": "p",
                        "accepted_answers": ["1"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(SuiteRunFatal, match="already in tasks.json"):
        load_answer_tasks(TASKS_PATH, web_tasks_path)
