"""Specifications for the workflow that reopens a personal pull request as the app.

The workflow runs its replacement step with a recording stand-in for ``gh``, so
each test sees the calls GitHub would get and the order they arrive in.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = Path(__file__).resolve().parents[1] / "workflows" / "reopen-pr-as-app.yml"
PROSE_CHECKER_PATH = (
    WORKFLOW_PATH.parents[2] / "packages" / "claude-dev-env" / "scripts" / "reply_prose_check.py"
)
REPLACE_STEP_NAME = "Replace the pull request"
OLD_URL = "https://github.com/owner/name/pull/3429"


def open_pull_request(**changed_fields: object) -> str:
    return json.dumps(
        [{"number": 3430, "base": "main", "isCrossRepository": False, **changed_fields}]
    )


def run_replace_step(
    tmp_path: Path,
    *,
    failing_action: str = "",
    open_pull_requests: str = "[]",
    **changed_fields: object,
) -> tuple[int, list[str], str]:
    pull_request_view = {
        "state": "OPEN",
        "author": {"login": "someone", "is_bot": False},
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
    (tmp_path / "open.json").write_text(open_pull_requests, encoding="utf-8")
    fake_gh = tmp_path / "gh"
    fake_gh.write_text(
        "#!/bin/bash\n"
        f'if [ "$2" = view ]; then cat "{tmp_path}/view.json"; exit 0; fi\n'
        'if [ "$2" = list ]; then\n'
        f'  [ "{failing_action}" = outage ] && exit 1\n'
        '  while [ $# -gt 1 ]; do\n'
        '    [ "$1" = --base ] && base="$2"; [ "$1" = --jq ] && query="$2"; shift\n'
        "  done\n"
        f'  jq --arg base "$base" "map(select(.base == \\$base)) | $query" "{tmp_path}/open.json"\n'
        "  exit\n"
        "fi\n"
        f'echo "$*" >> "{tmp_path}/calls"\n'
        'if [ "$2" = create ]; then\n'
        '  while [ "$1" != --body-file ]; do shift; done\n'
        f'  cp "$2" "{tmp_path}/sent.md"\n'
        "  set -- pr create\n"
        "fi\n"
        f'[ "{failing_action}" = outage ] && [ "$2" = create ] && exit 1\n'
        f'[ "$2" != "{failing_action}" ]\n',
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
            "GITHUB_SERVER_URL": "https://github.com",
            "PULL_REQUEST_NUMBER": "3429",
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


def test_should_close_the_old_one_then_open_the_new_one(tmp_path: Path) -> None:
    exit_status, all_calls, sent_body = run_replace_step(tmp_path)

    assert exit_status == 0
    assert [each_call.split()[1] for each_call in all_calls] == ["close", "create"]
    assert "--head feat/one --base main --title feat: one thing's title" in all_calls[1]
    assert "--draft" not in all_calls[1]
    assert sent_body.startswith(f"Some $(words) here.\n\nThis replaces {OLD_URL},")


def test_should_start_on_an_event_github_runs_in_a_public_repository() -> None:
    workflow = yaml.load(WORKFLOW_PATH.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)

    assert workflow["on"] == {"pull_request": {"types": ["opened"]}}


def test_should_drop_the_line_that_names_the_personal_login(tmp_path: Path) -> None:
    marker = '<!-- claude-projects-attribution: {"github_login":"someone"} -->'

    _, _, sent_body = run_replace_step(tmp_path, body=f"{marker}\nSome words here.\n\n{marker}")

    assert sent_body.startswith(f"Some words here.\n\n{marker}\n\nThis replaces {OLD_URL},")


def test_should_add_a_sentence_the_required_prose_check_accepts(tmp_path: Path) -> None:
    _, _, sent_body = run_replace_step(tmp_path, body="Some words here.")

    completed_check = subprocess.run(
        [sys.executable, str(PROSE_CHECKER_PATH)],
        input=sent_body,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed_check.returncode == 0, completed_check.stdout


@pytest.mark.parametrize("old_body", ["", None])
def test_should_open_the_new_one_when_the_old_one_had_no_description(
    tmp_path: Path, old_body: str | None
) -> None:
    exit_status, _, sent_body = run_replace_step(tmp_path, body=old_body)

    assert exit_status == 0
    assert f"This replaces {OLD_URL}," in sent_body


def test_should_carry_the_draft_state_and_the_hold_label_alone(tmp_path: Path) -> None:
    _, all_calls, _ = run_replace_step(
        tmp_path, isDraft=True, labels=[{"name": "hold"}, {"name": "size: S"}]
    )

    assert all_calls[1].endswith("--draft --label hold")


@pytest.mark.parametrize("failing_action", ["close", "create", "outage"])
def test_should_reopen_the_old_one_when_a_step_fails(tmp_path: Path, failing_action: str) -> None:
    exit_status, all_calls, _ = run_replace_step(tmp_path, failing_action=failing_action)

    assert exit_status != 0
    assert all_calls[-1] == "pr reopen 3429"


@pytest.mark.parametrize(
    "unrelated_pull_request",
    [{"base": "release"}, {"isCrossRepository": True}, {"number": 3429}],
)
def test_should_reopen_the_old_one_when_only_an_unrelated_one_is_open(
    tmp_path: Path, unrelated_pull_request: dict[str, object]
) -> None:
    _, all_calls, _ = run_replace_step(
        tmp_path,
        failing_action="create",
        open_pull_requests=open_pull_request(**unrelated_pull_request),
        labels=[{"name": "hold"}],
    )

    assert all_calls[-1] == "pr reopen 3429"


def test_should_keep_the_hold_when_the_new_one_opened_without_its_label(tmp_path: Path) -> None:
    exit_status, all_calls, _ = run_replace_step(
        tmp_path,
        failing_action="create",
        open_pull_requests=open_pull_request(),
        labels=[{"name": "hold"}],
    )

    assert exit_status != 0
    assert all_calls[-1] == "pr edit 3430 --add-label hold"


@pytest.mark.parametrize(
    "changed_fields",
    [
        {"state": "MERGED"},
        {"author": {"login": "app/opener", "is_bot": True}},
        {"isCrossRepository": True},
    ],
)
def test_should_leave_every_other_pull_request_alone(
    tmp_path: Path, changed_fields: dict[str, object]
) -> None:
    exit_status, all_calls, _ = run_replace_step(tmp_path, **changed_fields)

    assert exit_status == 0
    assert all_calls == []
