"""Pre-register, dry-run and import Claude web trials from saved events pages in a temporary eval root."""

from __future__ import annotations

import json
import time
from dataclasses import replace
from pathlib import Path

import pytest

from harness_suites.web_suite import load_answer_tasks, load_web_suite
from token_table_support.records import load_records, load_trials
from trial_support.order import trial_order
from trial_support.tests.suite_runs import (
    OTHER_ACCOUNT_DIGEST,
    manifest_rows,
    provenance_lines,
)
from trial_support.tests.web_captures import (
    FIXTURE_SESSION,
    RESULT_SEQUENCE,
    approve_arm,
    build_web_eval_root,
    capture_page,
    task_prompt,
    web_request,
    web_seams,
    without_memory_server,
    write_capture,
)
from trial_support.web_suite_run import (
    WebRequest,
    dry_run_web_suite,
    import_web_capture,
    write_web_preregistration_file,
)

TASK = "resolve-retry-budget"


@pytest.fixture
def eval_root(tmp_path: Path) -> Path:
    root = build_web_eval_root(tmp_path / "eval")
    assert (
        write_web_preregistration_file(
            web_request(root, arm_name=None, task_id=None), web_seams()
        )
        == 0
    )
    return root


def _capture(root: Path, name: str, **all_page_changes: str) -> Path:
    page = capture_page(task_prompt(root, TASK), **all_page_changes)
    return write_capture(root.parent / f"{name}.json", page)


def _import(root: Path, capture_path: Path, **all_request_changes: object) -> int:
    request = replace(web_request(root, capture_path), **all_request_changes)
    return import_web_capture(request, web_seams())


def _nothing_imported(root: Path) -> bool:
    return manifest_rows(root) == [] and not (root / "usage_records").exists()


def should_import_a_saved_chat_as_the_first_trial_of_its_arm_and_task(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    (row,) = manifest_rows(eval_root)
    assert (
        row["harness"],
        row["arm"],
        row["task_id"],
        row["trial_id"],
        row["outcome"],
    ) == (
        "claude-web",
        "baseline-s3",
        TASK,
        "t1",
        "pass",
    )
    assert (row["model"], row["reasoning_effort"]) == ("claude-fable-5-2", "high")
    (trial,) = load_trials(eval_root)
    assert (
        sum(each.uncached_input_tokens for each in load_records(eval_root, trial)) > 0
    )
    (line,) = provenance_lines(eval_root, "claude-web", "baseline-s3")
    assert (
        line["label"],
        line["prompt_count"],
        line["event_count"],
        line["effort_levels"],
    ) == (
        "captured",
        1,
        30,
        ["high"],
    )
    assert (line["suite_harness"], line["ladder_step"], line["broker_digest"]) == (
        "claude-web",
        3,
        "direct",
    )
    log_text = (eval_root / "run_logs" / "claude-web" / "baseline-s3.jsonl").read_text(
        encoding="utf-8"
    )
    assert FIXTURE_SESSION not in log_text


def should_take_the_next_trial_id_for_a_new_chat_and_refuse_a_chat_imported_before(
    eval_root: Path,
) -> None:
    first_capture = _capture(eval_root, "one")
    assert _import(eval_root, first_capture) == 0
    assert _import(eval_root, first_capture) == 2
    assert (
        _import(
            eval_root, _capture(eval_root, "two", session_identity="session-fixture-2")
        )
        == 0
    )
    assert [each_row["trial_id"] for each_row in manifest_rows(eval_root)] == [
        "t1",
        "t2",
    ]


def should_refuse_an_arm_and_task_that_hold_every_trial(eval_root: Path) -> None:
    for each_number in range(1, 6):
        each_capture = _capture(
            eval_root, f"c{each_number}", session_identity=f"session-{each_number}"
        )
        assert _import(eval_root, each_capture) == 0
    assert (
        _import(eval_root, _capture(eval_root, "c6", session_identity="session-6")) == 2
    )
    assert len(manifest_rows(eval_root)) == 5


def should_grade_a_wrong_answer_fail_and_still_write_it(eval_root: Path) -> None:
    assert (
        _import(eval_root, _capture(eval_root, "wrong", final_message="ANSWER: 7")) == 0
    )
    assert manifest_rows(eval_root)[0]["outcome"] == "fail"


def should_grade_a_chat_that_hit_its_turn_cap_fail_without_the_grader(
    eval_root: Path,
) -> None:
    page = capture_page(task_prompt(eval_root, TASK))
    for each_entry in page["data"]:
        if each_entry["sequence_num"] == str(RESULT_SEQUENCE):
            each_entry["payload"]["subtype"] = "error_max_turns"
    assert (
        _import(eval_root, write_capture(eval_root.parent / "capped.json", page)) == 0
    )
    assert manifest_rows(eval_root)[0]["outcome"] == "fail"


def should_refuse_a_chat_whose_prompt_is_another_task(eval_root: Path) -> None:
    page = capture_page(task_prompt(eval_root, "sum-settled-cents"))
    capture_path = write_capture(eval_root.parent / "other.json", page)
    assert _import(eval_root, capture_path) == 2
    assert _nothing_imported(eval_root)


def should_block_a_chat_served_by_another_model_and_write_nothing(
    eval_root: Path,
) -> None:
    page_text = json.dumps(capture_page(task_prompt(eval_root, TASK))).replace(
        '"model": "claude-fable-5-2"', '"model": "claude-opus-5-5"'
    )
    capture_path = eval_root.parent / "opus.json"
    capture_path.write_text(page_text, encoding="utf-8")
    assert _import(eval_root, capture_path) == 1
    assert _nothing_imported(eval_root)


def should_refuse_an_arm_that_waits_for_approval(eval_root: Path) -> None:
    assert (
        _import(eval_root, _capture(eval_root, "one"), all_arm_names=("no-memory",))
        == 2
    )
    assert _nothing_imported(eval_root)


def should_refuse_an_import_that_differs_from_the_preregistration(
    eval_root: Path,
) -> None:
    assert (
        _import(
            eval_root, _capture(eval_root, "one"), account_digest=OTHER_ACCOUNT_DIGEST
        )
        == 2
    )
    assert _import(eval_root, _capture(eval_root, "one"), order_seed=7) == 2
    assert _nothing_imported(eval_root)


def should_refuse_an_import_before_the_preregistration(tmp_path: Path) -> None:
    root = build_web_eval_root(tmp_path / "eval")
    assert _import(root, _capture(root, "one")) == 2
    assert _nothing_imported(root)


def should_refuse_a_fixture_whose_archive_left_the_suite_prefix(
    eval_root: Path,
) -> None:
    (eval_root / "fixture" / "README.md").write_text("Changed.\n", encoding="utf-8")
    assert _import(eval_root, _capture(eval_root, "one")) == 2
    assert _nothing_imported(eval_root)


def should_refuse_a_capture_that_is_not_utf8_text(eval_root: Path) -> None:
    capture_path = eval_root.parent / "binary.json"
    capture_path.write_bytes(b"\xff\xfe\x00")
    assert _import(eval_root, capture_path) == 2


def should_refuse_an_import_without_one_arm_one_task_and_a_capture(
    eval_root: Path,
) -> None:
    capture_path = _capture(eval_root, "one")
    assert _import(eval_root, capture_path, all_arm_names=()) == 2
    assert _import(eval_root, capture_path, task_id=None) == 2
    assert _import(eval_root, None) == 2


def should_dry_run_the_plan_quickly_and_write_nothing(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="run_trials.summary")
    started = time.monotonic()
    assert dry_run_web_suite(web_request(eval_root, arm_name=None, task_id=None)) == 0
    assert time.monotonic() - started < 2.0
    all_plan_lines = [
        each.getMessage()
        for each in caplog.records
        if each.getMessage().startswith("plan: ")
    ]
    assert len(all_plan_lines) == 2 * 5 * 5
    assert {each_line.split()[1] for each_line in all_plan_lines} == {
        "baseline-s3",
        "all-off-s3",
    }
    assert any("family fable" in each.getMessage() for each in caplog.records)
    assert any(
        each.getMessage() == "pre-registration: matches" for each in caplog.records
    )
    assert _nothing_imported(eval_root)


def should_write_the_preregistration_with_the_web_tasks_digest(eval_root: Path) -> None:
    (registered_file,) = (eval_root / "preregistration" / "claude-web").glob("*.json")
    assert registered_file.name.startswith("s3-")
    all_fields = json.loads(registered_file.read_text(encoding="utf-8"))
    assert all_fields["ladder_step"] == 3
    assert all_fields["harness"] == all_fields["suite_harness"] == "claude-web"
    assert all_fields["run_arms"] == ["all-off", "baseline"]
    assert all_fields["prior_trial_counts"] == {}
    assert len(all_fields["web_tasks_sha256"]) == 64
    assert "cli_version" not in all_fields


def should_name_no_path_or_session_in_the_provenance_fields(eval_root: Path) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    (line,) = provenance_lines(eval_root, "claude-web", "baseline-s3")
    assert not any(str(eval_root.parent) in str(each) for each in line.values())


def should_refuse_an_import_whose_arm_holds_trials_under_other_terms(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    log_path = eval_root / "run_logs" / "claude-web" / "baseline-s3.jsonl"
    all_lines = [
        json.loads(each_line)
        for each_line in log_path.read_text(encoding="utf-8").splitlines()
    ]
    log_path.write_text(
        "".join(
            json.dumps({**each_line, "grader_digest": "0" * 12}) + chr(10)
            for each_line in all_lines
        ),
        encoding="utf-8",
    )
    second_capture = _capture(eval_root, "two", session_identity="session-fixture-2")
    assert _import(eval_root, second_capture) == 2
    assert [each_row["trial_id"] for each_row in manifest_rows(eval_root)] == ["t1"]


def _write_preregistration(root: Path) -> int:
    return write_web_preregistration_file(
        web_request(root, arm_name=None, task_id=None), web_seams()
    )


def _registered_files(root: Path) -> dict[str, dict[str, object]]:
    return {
        each_path.name: json.loads(each_path.read_text(encoding="utf-8"))
        for each_path in sorted(
            (root / "preregistration" / "claude-web").glob("*.json")
        )
    }


def should_run_an_arm_approved_after_trials_ran_under_its_own_preregistration(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    (first_name,) = _registered_files(eval_root)
    first_bytes = (
        eval_root / "preregistration" / "claude-web" / first_name
    ).read_bytes()
    approve_arm(eval_root, "no-memory")
    assert _write_preregistration(eval_root) == 0
    all_files = _registered_files(eval_root)
    assert len(all_files) == 2
    (approved_name,) = set(all_files) - {first_name}
    assert all_files[approved_name]["run_arms"] == ["all-off", "baseline", "no-memory"]
    assert all_files[approved_name]["prior_trial_counts"] == {"baseline-s3": 1}
    assert (
        all_files[approved_name]["suite_digest"]
        == all_files[first_name]["suite_digest"]
    )
    assert (
        eval_root / "preregistration" / "claude-web" / first_name
    ).read_bytes() == first_bytes
    no_memory_page = without_memory_server(
        capture_page(task_prompt(eval_root, TASK), session_identity="session-fixture-2")
    )
    no_memory_capture = write_capture(
        eval_root.parent / "no-memory.json", no_memory_page
    )
    assert _import(eval_root, no_memory_capture, all_arm_names=("no-memory",)) == 0
    assert (
        _import(
            eval_root,
            _capture(eval_root, "three", session_identity="session-fixture-3"),
        )
        == 0
    )
    assert [
        (each_row["arm"], each_row["trial_id"]) for each_row in manifest_rows(eval_root)
    ] == [
        ("baseline-s3", "t1"),
        ("no-memory-s3", "t1"),
        ("baseline-s3", "t2"),
    ]


def should_refuse_to_replace_a_preregistration_after_its_trials_ran(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    assert _write_preregistration(eval_root) == 2
    approve_arm(eval_root, "no-memory")
    assert _write_preregistration(eval_root) == 0
    assert (
        _import(
            eval_root, _capture(eval_root, "two", session_identity="session-fixture-2")
        )
        == 0
    )
    assert _write_preregistration(eval_root) == 2


def should_refuse_an_approval_preregistration_under_another_seed(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    approve_arm(eval_root, "no-memory")
    request = replace(web_request(eval_root, arm_name=None, task_id=None), order_seed=7)
    assert write_web_preregistration_file(request, web_seams()) == 2
    assert len(_registered_files(eval_root)) == 1


def should_refuse_an_approval_preregistration_after_the_web_tasks_changed(
    eval_root: Path,
) -> None:
    assert _import(eval_root, _capture(eval_root, "one")) == 0
    web_tasks_path = eval_root / "harness_suites" / "claude_web_tasks.json"
    web_tasks_path.write_text(web_tasks_path.read_text(encoding="utf-8") + chr(10), encoding="utf-8")
    approve_arm(eval_root, "no-memory")
    request = web_request(eval_root, arm_name=None, task_id=None)
    assert write_web_preregistration_file(request, web_seams()) == 2
    assert len(_registered_files(eval_root)) == 1


def should_refuse_a_page_whose_init_event_contradicts_the_arm_settings(
    eval_root: Path,
) -> None:
    memory_capture = _capture(eval_root, "memory")
    assert _import(eval_root, memory_capture, all_arm_names=("all-off",)) == 2
    assert _nothing_imported(eval_root)
    no_memory_page = without_memory_server(capture_page(task_prompt(eval_root, TASK)))
    no_memory_capture = write_capture(eval_root.parent / "all-off.json", no_memory_page)
    assert _import(eval_root, no_memory_capture, all_arm_names=("all-off",)) == 0
    assert [each_row["arm"] for each_row in manifest_rows(eval_root)] == ["all-off-s3"]


def _dry_run_lines(
    caplog: pytest.LogCaptureFixture, request: WebRequest
) -> tuple[int, list[str]]:
    caplog.set_level("INFO", logger="run_trials.summary")
    exit_code = dry_run_web_suite(request)
    return exit_code, [each.getMessage() for each in caplog.records]


def should_dry_run_a_pilot_then_each_arm_whole_in_a_seeded_task_order(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    exit_code, all_lines = _dry_run_lines(
        caplog, web_request(eval_root, arm_name=None, task_id=None)
    )
    assert exit_code == 0
    all_steps = [
        each_line
        for each_line in all_lines
        if each_line.startswith(("pilot: ", "arm: ", "plan: "))
    ]
    assert all_steps[0].startswith("pilot: baseline-s3 ")
    assert all_steps[1].startswith("arm: baseline-s3 settings ")
    assert all_steps[27].startswith("arm: baseline-s3 done")
    assert all_steps[28].startswith("arm: all-off-s3 settings ")
    assert all_steps[-1].startswith("arm: all-off-s3 done")
    suite = load_web_suite(
        eval_root / "harness_suites" / "claude_web.json",
        3,
        eval_root / "tasks.json",
        eval_root / "harness_suites" / "claude_web_tasks.json",
    )
    task_by_id = load_answer_tasks(
        eval_root / "tasks.json", eval_root / "harness_suites" / "claude_web_tasks.json"
    )
    all_expected = [
        f"{each_task.task_id} {each_trial}"
        for each_task, each_trial in trial_order(
            [task_by_id[each_id] for each_id in suite.task_ids], 5, 20261205
        )
    ]
    for each_arm, each_lines in (
        ("baseline-s3", all_steps[2:27]),
        ("all-off-s3", all_steps[29:54]),
    ):
        assert [each_line.split()[1] for each_line in each_lines] == [each_arm] * 25
        assert [
            " ".join(each_line.split()[2:4]) for each_line in each_lines
        ] == all_expected
    first_task, first_trial = all_expected[0].split()
    assert f"--task-id {first_task}" in all_steps[0]
    assert first_trial == "t1"


def should_check_a_pilot_page_and_write_nothing(
    eval_root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pilot_request = web_request(eval_root, _capture(eval_root, "pilot"))
    exit_code, all_lines = _dry_run_lines(caplog, pilot_request)
    assert exit_code == 0
    assert any(each_line.startswith("pilot: checked ") for each_line in all_lines)
    assert not any(each_line.startswith("plan: ") for each_line in all_lines)
    assert _nothing_imported(eval_root)
    all_off_request = replace(pilot_request, all_arm_names=("all-off",))
    assert dry_run_web_suite(all_off_request) == 2
    other_task_request = replace(pilot_request, task_id="sum-settled-cents")
    assert dry_run_web_suite(other_task_request) == 2
    assert _nothing_imported(eval_root)
