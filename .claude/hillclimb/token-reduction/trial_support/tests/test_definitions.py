"""Check arms and tasks validation, including one model and effort per harness."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from trial_support.config.constants import EVAL_ROOT
from trial_support.definitions import (
    TrialRunFatal,
    load_arms,
    load_production_paths,
    load_tasks,
    select_arm,
)

BASE_ARM = {
    "harness": "claude-code",
    "arm": "baseline",
    "model": "claude-fable-5-2",
    "reasoning_effort": "high",
    "extra_cli_arguments": [],
    "prompt_prefix": "",
    "setting_sources": None,
    "max_turns": 60,
}


def _write(file_path: Path, document: object) -> Path:
    file_path.write_text(json.dumps(document))
    return file_path


def test_committed_arms_file_defines_the_baseline() -> None:
    baseline = select_arm(load_arms(EVAL_ROOT / "arms.json"), "baseline")
    assert (baseline.harness, baseline.arm, baseline.model, baseline.reasoning_effort) == (
        "claude-code",
        "baseline",
        "claude-fable-5-2",
        "high",
    )
    assert baseline.extra_cli_arguments == () and baseline.prompt_prefix == ""
    assert baseline.setting_sources is None and baseline.max_turns == 60
    assert baseline.built_in_tools is None and baseline.mcp_servers == "default"


def test_arms_of_another_harness_may_differ(tmp_path: Path) -> None:
    other = {**BASE_ARM, "harness": "codex", "model": "other-model", "reasoning_effort": "low"}
    all_arms = load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, other]}))
    assert select_arm(all_arms[:1], "baseline").model == "claude-fable-5-2"


@pytest.mark.parametrize(
    ("second_arm", "expected_text"),
    [
        ({**BASE_ARM, "arm": "lean", "model": "claude-other"}, "must share one model"),
        ({**BASE_ARM, "arm": "lean", "reasoning_effort": "low"}, "must share one model"),
        (BASE_ARM, "listed twice"),
        ({**BASE_ARM, "arm": "BASELINE"}, "differs only in letter case"),
        ({**BASE_ARM, "harness": "Claude-Code"}, "differs only in letter case"),
        ({**BASE_ARM, "arm": "bad name"}, "arm must match"),
        ({**BASE_ARM, "arm": "lean", "extra_cli_arguments": [""]}, "extra_cli_arguments"),
        ({**BASE_ARM, "arm": "lean", "unknown": 1}, "keys must be"),
        ({**BASE_ARM, "arm": "lean", "setting_sources": ""}, "setting_sources"),
        ({**BASE_ARM, "arm": "lean", "setting_sources": ["project"]}, "setting_sources"),
        ({**BASE_ARM, "arm": "lean", "max_turns": 0}, "max_turns"),
        ({**BASE_ARM, "arm": "lean", "max_turns": True}, "max_turns"),
        ({**BASE_ARM, "arm": "lean", "max_turns": "60"}, "max_turns"),
    ],
)
def test_bad_arms_are_refused(tmp_path: Path, second_arm: dict[str, object], expected_text: str) -> None:
    with pytest.raises(TrialRunFatal, match=expected_text):
        load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, second_arm]}))


def test_arms_of_one_harness_may_differ_in_setting_sources(tmp_path: Path) -> None:
    project_only = {**BASE_ARM, "arm": "project-only", "setting_sources": "project,local"}
    baseline, other = load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, project_only]}))
    assert (baseline.setting_sources, baseline.max_turns) == (None, 60)
    assert (other.setting_sources, other.max_turns) == ("project,local", 60)


def test_arms_of_one_harness_must_share_one_turn_cap(tmp_path: Path) -> None:
    shorter = {**BASE_ARM, "arm": "shorter", "max_turns": 30}
    with pytest.raises(TrialRunFatal, match="one max_turns"):
        load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, shorter]}))
    load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, {**shorter, "harness": "codex"}]}))


@pytest.mark.parametrize(
    "all_extra",
    [
        ["--allowedTools", "Read"],
        ["--permission-mode", "bypassPermissions"],
        ["--tools", "Bash"],
        ["--model", "claude-other"],
        ["--model=claude-other"],
        ["--effort", "low"],
        ["--max-turns", "500"],
        ["--setting-sources", "user"],
        ["--output-format", "json"],
        ["--append-system-prompt", "x", "--effort=low"],
        ["--allowed-tools", "Bash"],
        ["--disallowed-tools", "Edit"],
        ["--disallowedTools=Edit"],
        ["--dangerously-skip-permissions"],
        ["--fallback-model", "claude-other"],
        ["--settings", "settings.json"],
        ["--system-prompt", "Be brief."],
        ["--append-system-prompt", "Be brief."],
        ["--resume", "session"],
        ["--continue"],
        ["--mcp-config", "servers.json"],
        ["--strict-mcp-config"],
        ["--bare"],
        ["--restricted"],
        ["--safe-mode"],
    ],
)
def test_extra_arguments_that_override_runner_flags_are_refused(tmp_path: Path, all_extra: list[str]) -> None:
    with pytest.raises(TrialRunFatal, match="extra_cli_arguments may not set"):
        load_arms(_write(tmp_path / "arms.json", {"arms": [{**BASE_ARM, "extra_cli_arguments": all_extra}]}))


def test_other_extra_arguments_are_kept(tmp_path: Path) -> None:
    all_extra = ["--add-dir", "notes", "--modelx"]
    (arm,) = load_arms(_write(tmp_path / "arms.json", {"arms": [{**BASE_ARM, "extra_cli_arguments": all_extra}]}))
    assert arm.extra_cli_arguments == tuple(all_extra)


def test_select_arm_needs_exactly_one_match(tmp_path: Path) -> None:
    all_arms = load_arms(_write(tmp_path / "arms.json", {"arms": [BASE_ARM, {**BASE_ARM, "harness": "codex"}]}))
    with pytest.raises(TrialRunFatal, match="found 2"):
        select_arm(all_arms, "baseline")
    with pytest.raises(TrialRunFatal, match="found 0"):
        select_arm(all_arms, "missing")


def test_production_paths_load_beside_the_tasks(tmp_path: Path) -> None:
    task = {"task_id": "a", "kind": "answer", "prompt": "p", "accepted_answers": ["5"]}
    tasks_path = _write(tmp_path / "tasks.json", {"tasks": [task], "production_paths": ["pkg", "lib/core"]})
    assert [each.task_id for each in load_tasks(tasks_path)] == ["a"]
    assert load_production_paths(tasks_path) == ("pkg", "lib/core")
    assert load_production_paths(EVAL_ROOT / "tasks.json") == ("ledgerflow",)
    for each_paths in (None, [], ["../x"], ["/x"]):
        with pytest.raises(TrialRunFatal, match="production_paths"):
            load_production_paths(_write(tmp_path / "tasks.json", {"tasks": [task], "production_paths": each_paths}))
    with pytest.raises(TrialRunFatal, match="production_paths"):
        load_production_paths(_write(tmp_path / "tasks.json", {"tasks": [task]}))


def test_tasks_keep_their_full_fields(tmp_path: Path) -> None:
    task = {"task_id": "fix-window", "kind": "edit", "prompt": "Fix it.", "check_command": ["python", "-m", "pytest"]}
    (loaded,) = load_tasks(_write(tmp_path / "tasks.json", {"tasks": [task]}))
    assert loaded.task_id == "fix-window" and loaded.all_fields == task


@pytest.mark.parametrize(
    ("document", "expected_text"),
    [
        ({"tasks": []}, "nonempty list"),
        ({"tasks": [{"task_id": "a", "kind": "quiz", "prompt": "p"}]}, "kind must be"),
        ({"tasks": [{"task_id": "a", "kind": "answer", "prompt": ""}]}, "prompt must be"),
        ({"tasks": [{"task_id": "a", "kind": "answer", "prompt": "p"}] * 2}, "unique"),
        (
            {
                "tasks": [
                    {"task_id": "task-a", "kind": "answer", "prompt": "p"},
                    {"task_id": "TASK-A", "kind": "answer", "prompt": "p"},
                ]
            },
            "differs only in letter case",
        ),
        ({"other": []}, "tasks"),
        ({"tasks": [{"task_id": "a", "kind": "answer", "prompt": "p"}], "extra": 1}, "tasks"),
    ],
)
def test_bad_tasks_are_refused(tmp_path: Path, document: object, expected_text: str) -> None:
    with pytest.raises(TrialRunFatal, match=expected_text):
        load_tasks(_write(tmp_path / "tasks.json", document))


def test_repeated_json_key_is_refused(tmp_path: Path) -> None:
    (tmp_path / "arms.json").write_text('{"arms": [], "arms": []}')
    with pytest.raises(TrialRunFatal, match="cannot be read"):
        load_arms(tmp_path / "arms.json")
