"""Specifications for the workflow that reopens a personal pull request as the app.

The workflow runs its replacement step with a recording stand-in for ``gh``, so
each test sees the calls GitHub would get and the order they arrive in.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "workflows" / "reopen-pr-as-app.yml"
REPLACE_STEP_NAME = "Replace the pull request"
NEW_URL = "https://github.com/owner/name/pull/8"


def run_replace_step(
    tmp_path: Path, *, create_exit_status: int = 0, **changed_fields: object
) -> tuple[int, list[str], str]:
    pull_request_view = {
        "state": "OPEN",
        "author": {"login": "JonEcho"},
        "isCrossRepository": False,
        "headRefName": "feat/one",
        "baseRefName": "main",
        "title": "feat: one thing's title",
        "body": "Some $(words) here.\n",
        "isDraft": False,
        "labels": [],
        **changed_fields,
    }
    (tmp_path / "view.json").write_text(json.dumps(pull_request_view), encoding="utf-8")
    fake_gh = tmp_path / "gh"
    fake_gh.write_text(
        "#!/bin/bash\n"
        f'if [ "$2" = view ]; then cat "{tmp_path}/view.json"; exit 0; fi\n'
        f'echo "$*" >> "{tmp_path}/calls"\n'
        'if [ "$2" = create ]; then\n'
        '  while [ "$1" != --body-file ]; do shift; done\n'
        f'  cp "$2" "{tmp_path}/sent.md"\n'
        f'  [ {create_exit_status} = 0 ] && echo "{NEW_URL}"\n'
        f"  exit {create_exit_status}\n"
        "fi\n",
        encoding="utf-8",
    )
    fake_gh.chmod(0o755)
    workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    replace_step = next(
        each_step
        for each_step in workflow["jobs"]["reopen"]["steps"]
        if each_step["name"] == REPLACE_STEP_NAME
    )
    completed_step = subprocess.run(
        ["bash", "-e", "-c", replace_step["run"]],
        env={
            **replace_step["env"],
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "GH_TOKEN": "unused",
            "GH_REPO": "owner/name",
            "PULL_REQUEST_NUMBER": "7",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    calls_path = tmp_path / "calls"
    all_calls = calls_path.read_text(encoding="utf-8").splitlines() if calls_path.exists() else []
    sent_path = tmp_path / "sent.md"
    sent_body = sent_path.read_text(encoding="utf-8") if sent_path.exists() else ""
    return completed_step.returncode, all_calls, sent_body


def test_should_close_the_old_one_then_open_and_link_the_new_one(tmp_path: Path) -> None:
    exit_status, all_calls, sent_body = run_replace_step(tmp_path)

    assert exit_status == 0
    assert [each_call.split()[1] for each_call in all_calls] == ["close", "create", "comment"]
    assert "--head feat/one --base main --title feat: one thing's title" in all_calls[1]
    assert "--draft" not in all_calls[1]
    assert NEW_URL in all_calls[2]
    assert sent_body.startswith("Some $(words) here.\n\nThis replaces #7,")


@pytest.mark.parametrize("old_body", ["", None])
def test_should_open_the_new_one_when_the_old_one_had_no_description(
    tmp_path: Path, old_body: str | None
) -> None:
    exit_status, _, sent_body = run_replace_step(tmp_path, body=old_body)

    assert exit_status == 0
    assert "This replaces #7," in sent_body


def test_should_carry_the_draft_state_and_the_hold_label_alone(tmp_path: Path) -> None:
    _, all_calls, _ = run_replace_step(
        tmp_path, isDraft=True, labels=[{"name": "hold"}, {"name": "size: S"}]
    )

    assert all_calls[1].endswith("--draft --label hold")


def test_should_reopen_the_old_one_when_the_new_one_does_not_open(tmp_path: Path) -> None:
    exit_status, all_calls, _ = run_replace_step(tmp_path, create_exit_status=1)

    assert exit_status != 0
    assert [each_call.split()[1] for each_call in all_calls] == ["close", "create", "reopen"]


@pytest.mark.parametrize(
    "changed_fields",
    [
        {"state": "MERGED"},
        {"author": {"login": "app/repo-rulefile-sync"}},
        {"isCrossRepository": True},
        {"labels": [{"name": "keep-author"}]},
    ],
)
def test_should_leave_every_other_pull_request_alone(
    tmp_path: Path, changed_fields: dict[str, object]
) -> None:
    exit_status, all_calls, _ = run_replace_step(tmp_path, **changed_fields)

    assert exit_status == 0
    assert all_calls == []
