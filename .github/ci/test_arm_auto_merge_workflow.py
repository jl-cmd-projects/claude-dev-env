"""Specifications for the guards the Arm auto-merge workflow applies before it arms.

The workflow arms auto-merge on an open pull request so it joins the merge
queue once its checks pass. It leaves a pull request unarmed while that pull
request carries the hold label, or while it changes more than 400 lines with
no stated reason in its body.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "workflows" / "arm-auto-merge.yml"
ACTIONS_BOT_LOGIN = "app/github-actions"
ARM_STEP_NAME_PREFIX = "Arm auto-merge"
ARMED_WITHOUT_LOGIN = "armed-without-login"


def load_arm_step() -> dict:
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    return next(
        each_step
        for each_step in workflow["jobs"]["arm"]["steps"]
        if each_step.get("name", "").startswith(ARM_STEP_NAME_PREFIX)
    )


def run_arm_step(
    tmp_path: Path,
    *,
    label_names: tuple[str, ...] = (),
    additions: int = 10,
    deletions: int = 5,
    body: str = "",
    armed_by: str = "",
    merge_exit_status: int = 0,
) -> tuple[list[str], str]:
    auto_merge_request = None
    if armed_by == ARMED_WITHOUT_LOGIN:
        auto_merge_request = {"enabledBy": None}
    elif armed_by:
        auto_merge_request = {"enabledBy": {"login": armed_by}}
    pull_request_view = {
        "state": "OPEN",
        "autoMergeRequest": auto_merge_request,
        "labels": [{"name": each_name} for each_name in label_names],
        "additions": additions,
        "deletions": deletions,
        "body": body,
    }
    view_path = tmp_path / "view.json"
    view_path.write_text(json.dumps(pull_request_view), encoding="utf-8")
    merge_log_path = tmp_path / "merge-calls"
    fake_gh = tmp_path / "gh"
    fake_gh.write_text(
        "#!/bin/bash\n"
        'if [ "$1 $2" = "pr view" ]; then\n'
        f'  cat "{view_path}"\n'
        'elif [ "$1 $2" = "pr merge" ]; then\n'
        f'  echo "$*" >> "{merge_log_path}"\n'
        f"  exit {merge_exit_status}\n"
        "fi\n",
        encoding="utf-8",
    )
    fake_gh.chmod(0o755)
    arm_step = load_arm_step()
    step_environment = {
        **arm_step["env"],
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "GH_TOKEN": "unused",
        "GH_REPO": "owner/name",
        "PULL_REQUEST_NUMBER": "7",
    }
    completed_step = subprocess.run(
        ["bash", "-e", "-c", arm_step["run"]],
        env=step_environment,
        capture_output=True,
        text=True,
        check=merge_exit_status == 0,
    )
    merge_calls = (
        merge_log_path.read_text(encoding="utf-8").splitlines()
        if merge_log_path.exists()
        else []
    )
    return merge_calls, completed_step.stdout


def test_should_arm_an_eligible_pull_request_under_the_line_cap(tmp_path: Path) -> None:
    merge_calls, _ = run_arm_step(tmp_path, additions=300, deletions=100)

    assert merge_calls == ["pr merge 7 --auto"]


@pytest.mark.parametrize("hold_label_name", ("hold", "Hold", "HOLD"))
def test_should_leave_a_pull_request_with_the_hold_label_unarmed(
    tmp_path: Path, hold_label_name: str
) -> None:
    merge_calls, step_output = run_arm_step(
        tmp_path, label_names=("ci", hold_label_name)
    )

    assert merge_calls == []
    assert "it carries the hold label" in step_output


@pytest.mark.parametrize(
    "armed_by", (ACTIONS_BOT_LOGIN, "app/merge-app", "a-person", ARMED_WITHOUT_LOGIN)
)
def test_should_disarm_any_arming_once_the_hold_label_lands(
    tmp_path: Path, armed_by: str
) -> None:
    merge_calls, _ = run_arm_step(tmp_path, label_names=("hold",), armed_by=armed_by)

    assert merge_calls == ["pr merge 7 --disable-auto"]


def test_should_say_why_it_holds_before_a_failed_disarm(tmp_path: Path) -> None:
    merge_calls, step_output = run_arm_step(
        tmp_path, label_names=("hold",), armed_by="a-person", merge_exit_status=1
    )

    assert merge_calls == ["pr merge 7 --disable-auto"]
    assert "is not armed because it carries the hold label" in step_output


def test_should_disarm_any_arming_once_the_line_cap_is_passed(tmp_path: Path) -> None:
    merge_calls, _ = run_arm_step(tmp_path, additions=500, armed_by="a-person")

    assert merge_calls == ["pr merge 7 --disable-auto"]


@pytest.mark.parametrize("label_name", ("on-hold-later", "risk,hold"))
def test_should_match_the_hold_label_by_its_whole_name(
    tmp_path: Path, label_name: str
) -> None:
    merge_calls, _ = run_arm_step(tmp_path, label_names=(label_name,))

    assert merge_calls == ["pr merge 7 --auto"]


def test_should_leave_a_pull_request_over_the_line_cap_unarmed(tmp_path: Path) -> None:
    merge_calls, step_output = run_arm_step(tmp_path, additions=300, deletions=101)

    assert merge_calls == []
    assert "it changes 401 lines" in step_output


def test_should_arm_a_pull_request_over_the_cap_that_states_its_reason(
    tmp_path: Path,
) -> None:
    merge_calls, _ = run_arm_step(
        tmp_path,
        additions=900,
        body="## What this does\r\n\tOver 400 lines because the fixture is one file.\n",
    )

    assert merge_calls == ["pr merge 7 --auto"]


@pytest.mark.parametrize(
    "reason_line",
    (
        "Over 400 lines because\r\n",
        "Over 400 lines because: \n",
        "Over 400 lines because",
        "Over 400 lines becauseX",
    ),
)
def test_should_hold_when_the_reason_line_names_no_reason(
    tmp_path: Path, reason_line: str
) -> None:
    merge_calls, step_output = run_arm_step(
        tmp_path, additions=900, deletions=0, body=reason_line
    )

    assert merge_calls == []
    assert "it changes 900 lines" in step_output


@pytest.mark.parametrize(
    "reason_line",
    (
        "- Over 400 lines because the fixture is one file.",
        "**Over 400 lines because** the fixture is one file.",
        "over 400 lines because the fixture is one file.",
        "+ Over 400 lines because the fixture is one file.",
        "1. Over 400 lines because the fixture is one file.",
        "2) Over 400 lines because the fixture is one file.",
    ),
)
def test_should_arm_when_the_reason_line_carries_list_or_bold_marks(
    tmp_path: Path, reason_line: str
) -> None:
    merge_calls, _ = run_arm_step(tmp_path, additions=900, body=reason_line)

    assert merge_calls == ["pr merge 7 --auto"]


def test_should_hold_when_the_reason_phrase_only_sits_inside_a_sentence(
    tmp_path: Path,
) -> None:
    merge_calls, step_output = run_arm_step(
        tmp_path,
        additions=900,
        body="I am not writing Over 400 lines because of this.",
    )

    assert merge_calls == []
    assert "no body line that starts 'Over 400 lines because'" in step_output


@pytest.mark.parametrize("event_type", ("labeled", "unlabeled", "edited"))
def test_should_run_again_when_a_label_or_the_body_changes(event_type: str) -> None:
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    triggers = workflow.get("on", workflow.get(True))

    assert event_type in triggers["pull_request"]["types"]
